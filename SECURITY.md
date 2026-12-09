# Beveiliging van de OAI-tester

Dit document beschrijft wat `OAI-tester` doet en hoe het beveiligd is. 
- welke aanvallen we verwachten, 
- hoe daartegen is beschermd, 
- wat bewust of onbewust **niet** is afgedekt. 

## 1. Samenvatting

- De tool is een kleine lokale webserver `server.py` (Python standard library) en één HTML-pagina. Hij luistert alleen op `127.0.0.1` (`localhost`).
- De server **haalt op verzoek van de gebruiker willekeurige `http(s)`-URL's op** en geeft het antwoord aan de pagina. Dat is de functie van de tool, en tegelijk het belangrijkste risico: het is een soort doorgeefluik (proxy) vanaf de computer van de gebruiker.
- Tegen misbruik **door websites in de browser** (cross-site verzoeken en DNS rebinding) is beschermd met twee controles: de `Host`-header en een eigen verzoekheader.
- Er is **geen authenticatie**. Wie op de computer zelf een verbinding met de poort kan maken, kan de tool gebruiken. 
- De tool is dus **niet geschikt voor gedeelde servers** met meerdere gebruikers tegelijk (zie 5).
- De tool stuurt niets naar derden, bevat geen telemetrie en laadt geen externe scripts of lettertypen.

## 2. Wat de tool doet

```
Browser-tabblad  ──►  server.py (127.0.0.1:poort)  ──►  OAI-server die de gebruiker invult
 (index.html)  ◄──                                   ◄──
```

De server heeft de volgende adressen:

| Adres | Taak |
|---|---|
| `/` en `/style.css` | levert de pagina en de opmaak. Alleen deze twee vaste bestanden worden geserveerd |
| `/fetch?url=…` | haalt de opgegeven URL op (alleen `GET`) en geeft het antwoord door |
| `/baseurls` (GET en POST) | leest en wijzigt `baseurls.json` naast `server.py` |
| `/spiekbrief` (POST) | voegt een URL met notitie toe aan `spiekbrief.json` en maakt `spiekbrief.html` opnieuw |
| `/spiekbrief.html` (GET) | toont de spiekbrief, met een `Content-Security-Policy` die scripts verbiedt |
| al het andere | `404` |

Er worden geen andere bestanden geserveerd, en geen pad dat de gebruiker invoert wordt als bestandsnaam gebruikt. Er is dus geen route om andere bestanden van de computer uit te lezen.

Ook doorverwijzingen (redirects) van een OAI-server worden alleen gevolgd als ze naar `http(s)` gaan. De opener in `server.py` kent geen andere protocollen, dus een doorverwijzing naar `ftp://`, `file://` of `data:` geeft een foutmelding. Dit is nagelopen met een nagebootste server die doorverwijst.

## 3. Aanvallen via de browser, en hoe die zijn afgedekt

Het idee: een programma dat op `127.0.0.1` luistert, is niet alleen bereikbaar voor het tabblad van de gebruiker, maar voor **elke pagina in dezelfde browser**. Het verzoek komt via de browser van de gebruiker, dus met de rechten van de gebruiker. Daarom zou een kwaadwillende website de tool kunnen proberen te gebruiken om URL's op te halen (bijvoorbeeld op het interne netwerk) of om `baseurls.json` te wijzigen. Zulke aanvallen zijn in het wild voorgekomen bij lokale diensten, onder meer bij de Zoom-client (2019) en het wachtwoordbeheer van Trend Micro (2016).

### Aanval A: een cross-site verzoek

Een website `evil.example` laat de browser een verzoek sturen naar `http://127.0.0.1:<poort>/fetch?url=…`. De browser laat eenvoudige verzoeken door, maar blokkeert dat de pagina het antwoord leest. Het verzoek zelf zou de server wel uitvoeren.

**Maatregel:** de server eist de header `X-OAI-Tester: 1` bij `/fetch` en bij elke `POST`. Een eigen header maakt van het verzoek een "ingewikkeld" verzoek: de browser stuurt eerst een voorverzoek (`OPTIONS`) en stuurt het echte verzoek alleen als de server daarmee instemt. De server beantwoordt `OPTIONS` met `501` en stuurt nergens `Access-Control-*`-headers mee. De browser stuurt het echte verzoek dus nooit.

### Aanval B: DNS rebinding

De aanvaller beheert de DNS voor `evil.example`. Eerst wijst die naam naar zijn eigen server en wordt zijn pagina geladen. Daarna, met een zeer korte geldigheidsduur, wijst dezelfde naam naar `127.0.0.1`. Voor de browser is het nog steeds dezelfde herkomst (zelfde naam en poort), dus geldt CORS niet meer en mag de pagina antwoorden lezen. Het verzoek bereikt jouw tool, maar draagt `Host: evil.example:<poort>`.

**Maatregel:** de server accepteert alleen verzoeken met `Host: 127.0.0.1:<poort>` of `Host: localhost:<poort>`. Alles wat anders is krijgt `403`. Dit geldt voor alle adressen, ook voor de pagina zelf.

**Het risico op zo'n aanval is laag**. De aanvaller moet weten dat er een tool draait en op welke poort (hij kan gangbare poorten als 8000 en 8001 proberen), en hij moet de gebruiker op zijn pagina krijgen via bijvoorbeeld een link of een onzichtbaar kader. Moderne browsers hebben daarnaast eigen maatregelen (onder meer Private Network Access in Chrome). De controle kost vrijwel niets. Mede daarom wordt hij gedaan. 

### Weergave van antwoorden (XSS)

Een kwaadwillende OAI-server zou kunnen proberen om scriptcode in zijn antwoord te stoppen. De pagina zet antwoorden **nooit als HTML in de pagina**: alle onderdelen worden als tekstknooppunten opgebouwd (`createElement`, `textContent`, `append`). In de code komt geen `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` of `eval` voor. Het antwoord wordt door de server bovendien als `application/octet-stream` met `X-Content-Type-Options: nosniff` doorgegeven, zodat de browser het niet als pagina behandelt.

## 4. Zelf controleren

Start de tool op een poort, bijvoorbeeld `python server.py --port 8765`, en voer uit (in PowerShell met `curl.exe`; in een Unix-shell `curl`):

| # | Verzoek | Verwacht | Waargenomen |
|---|---|---|---|
| 1 | `curl.exe -i http://127.0.0.1:8765/` | `200` | `200` |
| 2 | zelfde met `-H "Host: evil.example:8765"` | `403` | `403` |
| 3 | `curl.exe -i "http://127.0.0.1:8765/fetch?url=http://127.0.0.1:1/"` (zonder eigen header) | `403` | `403` |
| 4 | zelfde met `-H "X-OAI-Tester: 1"` | wordt uitgevoerd; mislukt alleen omdat er op poort 1 niets luistert | `502` |
| 5 | zelfde als 4, met `-H "Host: evil.example:8765"` | `403` | `403` |
| 6 | `curl.exe -i -X OPTIONS -H "Origin: http://evil.example" -H "Access-Control-Request-Method: GET" -H "Access-Control-Request-Headers: x-oai-tester" http://127.0.0.1:8765/fetch` | geen toestemming | `501`, geen `Access-Control-*` |
| 7 | `curl.exe -i -X POST -d "{}" http://127.0.0.1:8765/baseurls` (zonder eigen header) | `403` | `403` |
| 8 | `curl.exe -i http://127.0.0.1:8765/server.py` | `404` | `404` |

Rij 4 is geen weigering: het laat zien dat een verzoek mét de juiste header en `Host` wel wordt uitgevoerd. `502` komt doordat er op poort 1 niets luistert.

Ook te controleren in de code (`server.py`): `local_only()` (de `Host`-controle), de controle op `X-OAI-Tester` in `do_GET` en `do_POST`, `build_opener()` (alleen `http(s)`, ook bij doorverwijzingen) en `change_baseurls()` (validatie van de lijst).

## 5. Bewuste keuzes en restrisico's

Het onderstaande is **niet** afgedekt. 

1. **Open doorgeefluik, bewust.** `/fetch` haalt elke `http(s)`-URL op, ook interne adressen (`localhost`, `192.168.x.x`, `10.x.x.x`, cloud-metadata-adressen). Hiermee kunnen OAI-servers op het eigen netwerk worden getest. Het is een feature van de tool. Voor een  gebruiker is dit hetzelfde als wat een browser al kan. Het risico ontstaat als iemand anders dan de gebruiker de tool kan aansturen (punt 2).
2. **Geen authenticatie en geen aparte gebruikers.** Elk proces dat op dezelfde computer een verbinding met de poort kan maken en de twee vereisten meestuurt (de juiste `Host` en de eigen header), kan de tool gebruiken en `baseurls.json` wijzigen. Dit kan een onafhankelijk proces zijn, of een proces dat een andere gebruiker op dezelfde machine heeft gestart. 
Om deze reden mag de tool **nooit draaien op een gedeelde server** (bijvoorbeeld Terminal Server of RDS met meerdere gelijktijdige gebruikers) en **niet op een andere interface dan `127.0.0.1`**. De adres-instelling staat vast in `main()` in `server.py`.
3. **Uitgepakte antwoorden zijn niet begrensd.** Wat de server ontvangt is begrensd tot 20 MB. Geeft een OAI-servergecomprimeerde data terug op een request van de tool, dan wordt die gewoon uitgepakt. Een kwaadwillende server kan zo veel geheugen laten gebruiken. Alleen de gebruiker zelf kan dit uitlokken, en het kan de tool laten vastlopen.
4. **Geen logboek.** `server.py` schrijft geen toegangslog. Wie wil zien welke URL's zijn opgehaald, kan dat nu niet terugvinden.
5. **Geen versleuteling.** De verbinding op `127.0.0.1` is gewone HTTP. Dit is gebruikelijk voor lokale tools omdat het verkeer de computer niet verlaat. `server.py` serveert niets aan andere machines.  
6. **Geen extra beveiligingsheaders voor de pagina** (zoals `Content-Security-Policy` of een verbod op insluiten in kaders). Omdat antwoorden nooit als HTML worden ingevoegd is dit risico te verwaarlozen. 
7. **Geen beperking op aantal verbindingen of verzoeken.** Een lokaal programma zou de server kunnen overbelasten. Alleen relevant op een gedeelde computer.

## 6. Gegevens en afhankelijkheden

- **Opslag:** alleen `baseurls.json` en de spiekbrief (zie hieronder). Bij `baseurls.json` gaat het om een lijst van BaseURL's, maximaal 500, alleen `http(s)`, maximaal 2000 tekens per stuk). Het bestand wordt in één stap vervangen, een kapot bestand wordt niet overschreven. Er worden geen antwoorden, records of logs bewaard.
- **Spiekbrief:** `spiekbrief.json` en `spiekbrief.html` bevatten URL's die de gebruiker zelf heeft toegevoegd, met een optionele notitie (maximaal 1000 stuks, 2000 tekens per URL, 200 per notitie, alleen `http(s)`). Alle waarden worden bij het maken van de HTML geëscaped, en links krijgen `rel="noopener noreferrer"`. Dit is met kwaadaardige invoer getest (`<script>`, `"><…>`, `javascript:`, `file:`). Omdat de spiekbrief ook los van de tool wordt geopend, kan die geen CSP meekrijgen buiten de tool om. Binnen de tool wordt de pagina met een CSP geserveerd.
- **Netwerkverkeer naar buiten:** uitsluitend `GET`-verzoeken naar de BaseURL die de gebruiker invult, met `User-Agent: OAI-tester/1.0`. Geen cookies, geen inloggegevens, geen telemetrie.
- **Afhankelijkheden:** alleen de Python-standaardbibliotheek. De pagina laadt geen scripts, lettertypen of afbeeldingen van buiten.
- **Python-versie:** getest met 3.14. Een ICT-afdeling hoort een door hen ondersteunde, bijgewerkte Python-versie te gebruiken.

## 7. Korte antwoorden op vragen die je kunt krijgen

- **"Kan een website mijn tool gebruiken?"** Niet via een gewoon cross-site verzoek (eigen header, geen CORS) en niet via DNS rebinding (`Host`-controle). Beide zijn met een verzoek nagelopen.
- **"Staat de tool open op het netwerk?"** Nee. Hij luistert alleen op `127.0.0.1`.
- **"Kan iemand er bestanden van mijn computer mee lezen?"** Nee. Er worden alleen twee vaste bestanden geserveerd, en `file://` wordt geweigerd. Ook een doorverwijzing van een OAI-server naar `ftp://` of `file://` wordt geweigerd.
- **"Kan de tool bij interne systemen?"** Ja, net als elke browser. Dat is de bedoeling. Dit is een kwestie van de gebruiker vertrouwen.
- **"Waarom geen wachtwoord?"** Omdat de tool alleen voor de gebruiker zelf op de eigen computer bedoeld is. Op een gedeelde server is dat een reden om de tool niet te gebruiken.
- **"Kan er schadelijke code in een OAI-antwoord zitten?"** Antwoorden worden alleen als tekst getoond, nooit als HTML of script uitgevoerd.
