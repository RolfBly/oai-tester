"""OAI-tester: lokale server voor index.html en style.css plus een doorgeefluik naar OAI-PMH-servers.

Start met:  python server.py [--port 8000]
"""
import argparse
import gzip
import html
import http.client
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PAGE = Path(__file__).with_name("index.html")
STYLE = PAGE.with_name("style.css")
TIMEOUT = 60
MAX_BYTES = 20 * 1024 * 1024
DNS_ATTEMPTS = 3
BASEURLS = PAGE.with_name("baseurls.json")
CHEAT_JSON = PAGE.with_name("spiekbrief.json")
CHEAT_HTML = PAGE.with_name("spiekbrief.html")
MAX_BASEURLS = 500
MAX_URL_LENGTH = 2000
baseurls_lock = threading.Lock()


def read_baseurls():
    """Lees de lijst. Een ontbrekend bestand is een lege lijst; een kapot bestand een fout (niet overschrijven)."""
    try:
        data = json.loads(BASEURLS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(data, list) or not all(isinstance(u, str) for u in data):
        raise ValueError("baseurls.json moet een lijst met teksten zijn.")
    return data


def write_baseurls(urls):
    temp = BASEURLS.with_suffix(".json.tmp")
    text = json.dumps(sorted(urls, key=str.lower), indent=2, ensure_ascii=False)
    temp.write_text(text + chr(10), encoding="utf-8")
    os.replace(temp, BASEURLS)  # atomair: nooit een half bestand


def change_baseurls(add=None, remove=None):
    with baseurls_lock:
        urls = read_baseurls()
        before = list(urls)
        if remove in urls:
            urls.remove(remove)
        if add is not None and add not in urls:
            if urlsplit(add).scheme.lower() not in ("http", "https") or len(add) > MAX_URL_LENGTH:
                raise ValueError("Geen geldige http(s)-URL.")
            if len(urls) >= MAX_BASEURLS:
                raise ValueError("De lijst is vol.")
            urls.append(add)
        if urls != before:
            write_baseurls(urls)
        return sorted(urls, key=str.lower)


VERBS = ["Identify", "ListMetadataFormats", "ListSets", "ListIdentifiers", "ListRecords", "GetRecord"]
MAX_CHEAT_ENTRIES = 1000
MAX_NOTE_LENGTH = 200
cheat_lock = threading.Lock()

CHEAT_STYLE = """
body { background: #000; color: #ddd; font: 14px system-ui, sans-serif; margin: 2em; max-width: 90ch; }
h1 { font-size: 1.4em; } h2 { font-size: 1em; margin: 1.5em 0 .3em; font-family: Consolas, monospace; }
ul { list-style: none; padding: 0; margin: 0; }
li { margin: .3em 0; font-family: Consolas, monospace; overflow-wrap: anywhere; }
a { color: #8ab4f8; } b { color: #ff6666; } .note { color: #9a9aa5; font-family: system-ui, sans-serif; }
"""


def read_cheatsheet():
    try:
        data = json.loads(CHEAT_JSON.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(data, list) or not all(
        isinstance(e, dict) and isinstance(e.get("url"), str) and isinstance(e.get("note", ""), str) for e in data
    ):
        raise ValueError("spiekbrief.json heeft een onverwachte opbouw.")
    return data


def render_cheatsheet(entries):
    """Maak de spiekbrief als eenvoudige, op zichzelf staande HTML. Alle waarden worden geescaped."""
    def verb_of(entry):
        verb = parse_qs(urlsplit(entry["url"]).query).get("verb", [""])[0]
        return VERBS.index(verb) if verb in VERBS else len(VERBS)

    groups = {}
    for entry in entries:
        groups.setdefault(entry["url"].split("?")[0], []).append(entry)
    body = []
    for base in sorted(groups, key=str.lower):
        body.append(f"<h2>{html.escape(base)}</h2>")
        body.append("<ul>")
        for entry in sorted(groups[base], key=verb_of):  # sorted() is stabiel: invoegvolgorde blijft behouden
            verb = parse_qs(urlsplit(entry["url"]).query).get("verb", [""])[0]
            note = entry.get("note", "")
            body.append(
                f'<li><b>{html.escape(verb)}</b> <a href="{html.escape(entry["url"])}" target="_blank" '
                f'rel="noopener noreferrer">{html.escape(entry["url"])}</a>'
                + (f' <span class="note">{html.escape(note)}</span>' if note else "")
                + "</li>"
            )
        body.append("</ul>")
    if not entries:
        body.append("<p>Nog leeg. Gebruik in de OAI-tester de knop 'Voeg URL toe aan spiekbrief'.</p>")
    parts = [
        '<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><title>OAI-spiekbrief</title>',
        f"<style>{CHEAT_STYLE}</style></head><body><h1>OAI-spiekbrief</h1>",
        *body,
        "</body></html>",
    ]
    return chr(10).join(parts) + chr(10)


def add_to_cheatsheet(url, note):
    if not isinstance(url, str) or urlsplit(url).scheme.lower() not in ("http", "https") or len(url) > MAX_URL_LENGTH:
        raise ValueError("Geen geldige http(s)-URL.")
    note = note.strip() if isinstance(note, str) else ""
    if len(note) > MAX_NOTE_LENGTH:
        raise ValueError(f"De notitie is langer dan {MAX_NOTE_LENGTH} tekens.")
    with cheat_lock:
        entries = read_cheatsheet()
        existing = next((e for e in entries if e["url"] == url), None)
        if existing:
            if note:
                existing["note"] = note
        elif len(entries) >= MAX_CHEAT_ENTRIES:
            raise ValueError("De spiekbrief is vol.")
        else:
            entries.append({"url": url, "note": note})
        for path, text in ((CHEAT_JSON, json.dumps(entries, indent=2, ensure_ascii=False) + chr(10)),
                           (CHEAT_HTML, render_cheatsheet(entries))):
            temp = path.with_name(path.name + ".tmp")
            temp.write_text(text, encoding="utf-8")
            os.replace(temp, path)  # atomair
        return len(entries)


def fetch_with_retry(url):
    """Als fetch, maar probeert opnieuw als de DNS-opzoeking mislukt. Geeft ook het aantal pogingen."""
    for attempt in range(1, DNS_ATTEMPTS + 1):
        try:
            return fetch(url), attempt
        except urllib.error.URLError as error:
            if not isinstance(error.reason, socket.gaierror) or attempt == DNS_ATTEMPTS:
                raise
            time.sleep(1)


def build_opener():
    """Opener die alleen http en https kent. De standaardopener volgt ook doorverwijzingen naar ftp://."""
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.ProxyHandler(),
        urllib.request.UnknownHandler(),  # alle andere schema's: fout
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPRedirectHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)
    return opener


OPENER = build_opener()


def fetch(url):
    """Haal url op. Geeft (status, content_type, eind-url, body) terug, ook bij HTTP-fouten."""
    if urlsplit(url).scheme.lower() not in ("http", "https"):
        raise ValueError("Alleen http- en https-URL's zijn toegestaan.")
    request = urllib.request.Request(url, headers={"User-Agent": "OAI-tester/1.0"})
    try:
        response = OPENER.open(request, timeout=TIMEOUT)
    except urllib.error.HTTPError as error:
        response = error  # de body van een foutantwoord is juist interessant
    with response:
        body = response.read(MAX_BYTES + 1)
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            body = gzip.decompress(body)
        if len(body) > MAX_BYTES:
            raise ValueError("Antwoord is groter dan 20 MB.")
        return response.status, response.headers.get("Content-Type", ""), response.url, body


class Handler(BaseHTTPRequestHandler):
    def local_only(self):
        """Alleen aanroepen via localhost accepteren (beschermt tegen DNS rebinding)."""
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_POST(self):
        # De eigen header kan een andere website niet meesturen zonder CORS-toestemming.
        if not self.local_only() or self.headers.get("X-OAI-Tester") != "1":
            return self.reply(403, b"Verboden")
        path = urlsplit(self.path).path
        if path not in ("/baseurls", "/spiekbrief"):
            return self.reply(404, b"Niet gevonden")
        try:
            length = int(self.headers.get("Content-Length", ""))
            if not 0 < length <= 10_000:
                raise ValueError("Verzoek te groot of leeg.")
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict):
                raise ValueError("Verwacht een JSON-object.")
            if path == "/spiekbrief":
                result = add_to_cheatsheet(request.get("url"), request.get("note"))
            else:
                add, remove = request.get("add"), request.get("remove")
                if not all(v is None or isinstance(v, str) for v in (add, remove)):
                    raise ValueError("'add' en 'remove' moeten tekst zijn.")
                result = change_baseurls(add, remove)
        except (ValueError, OSError) as error:  # ook ongeldige JSON (ValueError)
            return self.reply(400, str(error).encode("utf-8"))
        self.reply(200, json.dumps(result).encode("utf-8"), "application/json")

    def do_GET(self):
        if not self.local_only():
            return self.reply(403, b"Verboden")

        parts = urlsplit(self.path)
        if parts.path in ("/", "/index.html"):
            return self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if parts.path == "/style.css":
            return self.reply(200, STYLE.read_bytes(), "text/css; charset=utf-8")
        if parts.path == "/spiekbrief.html":
            try:
                page = render_cheatsheet(read_cheatsheet()).encode("utf-8")
            except (ValueError, OSError) as error:
                return self.reply(500, str(error).encode("utf-8"))
            # Zelfs als er ooit iets onverwachts in zou staan, mag deze pagina geen scripts uitvoeren.
            return self.reply(200, page, "text/html; charset=utf-8",
                              {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
        if parts.path not in ("/fetch", "/baseurls"):
            return self.reply(404, b"Niet gevonden")

        # Andere websites kunnen deze header niet meesturen zonder CORS-toestemming.
        if self.headers.get("X-OAI-Tester") != "1":
            return self.reply(403, b"Verboden")

        if parts.path == "/baseurls":
            try:
                urls = sorted(read_baseurls(), key=str.lower)
            except (ValueError, OSError) as error:
                return self.reply(500, str(error).encode("utf-8"))
            return self.reply(200, json.dumps(urls).encode("utf-8"), "application/json")

        url = parse_qs(parts.query).get("url", [""])[0]
        start = time.perf_counter()
        try:
            (status, content_type, final_url, body), attempts = fetch_with_retry(url)
        except (OSError, ValueError, http.client.HTTPException) as error:
            return self.reply(502, str(error).encode("utf-8"))
        self.reply(200, body, "application/octet-stream", {
            "X-Upstream-Status": str(status),
            "X-Upstream-Attempts": str(attempts),
            "X-Upstream-Type": content_type,
            "X-Upstream-Url": final_url,
            "X-Upstream-Ms": str(round((time.perf_counter() - start) * 1000)),
        })

    def reply(self, status, body, content_type="text/plain; charset=utf-8", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description="Lokale OAI-PMH-tester")
    parser.add_argument("--port", type=int, default=8000)
    port = parser.parse_args().port
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"OAI-tester draait op http://127.0.0.1:{port}  (stoppen met Ctrl+C)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
