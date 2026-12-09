# OAI-tester

Een hulpmiddeltje om OAI-PMH-servers (versie 2.0) handmatig te testen. Je voert een BaseURL in, klikt op de verbs in logische volgorde en ziet het XML-antwoord in een scrollbaar venster. Het is bedoeld voor testen en controleren, niet voor harvesten. Ontvangen data wordt niet bewaard. Wel wordt een lijst eerder gebruikte URL's bijgehouden en kun je een spiekbrief maken met aanklikbare URL's die werken, om te delen met wie dat leuk vindt. 

## Wat je nodig hebt

- Python 3 (getest met 3.14). 
- Een recente browser (Chrome, Edge of Firefox).

## Starten

```
python server.py
```

Open daarna http://127.0.0.1:8000. Een andere poort kan met `python server.py --port 8001`. Stoppen doe je met Ctrl+C.

De server luistert alleen op `127.0.0.1` (localhost). 

### Waarom een Python-server?

Een gewone HTML-pagina mag het antwoord van een andere server alleen lezen als die server dat via CORS toestaat, en veel OAI-servers doen dat niet. `server.py` haalt de antwoorden daarom op en geeft ze aan de pagina door.

## Gebruik

1. Vul een **BaseURL** in, bijvoorbeeld `https://voorbeeld.nl/oai`. Een BaseURL die al een queryreeks bevat (`…/oai.ashx?db=museum`) werkt ook.
2. Klik op de verbs, en kijk naar de antwoorden. Een logische volgorde om mee te beginnen is: 
   `Identify` → `ListMetadataFormats` → `ListSets` → `ListIdentifiers` → `ListRecords` → `GetRecord`
3. Vul waar nodig `metadataPrefix`, `set`, `from`, `until` en `identifier` in. Elke knop gebruikt alleen de velden die volgens OAI-PMH 2.0 bij dat verb horen; de andere velden mogen dus gewoon ingevuld blijven staan.
4. Bij een `resumptionToken` in het antwoord wordt **Volgende pagina** actief.
5. Werkende URL's kun je voorzien van een kort commentaar en opslaan in een html-spiekbriefje dat je door kunt geven of zelf gebruiken voor later.  

### Handige functies

- **Verzonden URL** staat in een eigen veld. Je kunt hem aanpassen en met **Verstuur** opnieuw versturen, bijvoorbeeld om een afwijkend argument te proberen.
- Boven de respons staat het tijdstip van verzenden, de verstreken wachttijd (zolang er nog geen antwoord is), de HTTP-status, de responstijd, de grootte en het `Content-Type`. Ook OAI-foutcodes en doorverwijzingen worden gemeld.
- De XML-respons wordt getoond zoals de server het stuurt, dus met `&amp;` waar de server dat gebruikt. Elementen met onderliggende elementen zijn in te klappen met `−` en `+`. 
- Een **identifier** of **setSpec** in het antwoord is aanklikbaar en wordt dan overgenomen in het bijbehorende veld.
- Mislukt een DNS-lookup (dus als het tooltje de server niet kan vinden), dan volgen er nog maximaal 2 pogingen. Dit wordt weergegeven op de statusregel.

### Set bij GetRecord

Volgens de OAI-PMH 2.0-specificatie moeten identifiers binnen een repository (BaseURL) uniek zijn. Voor `GetRecord` zijn daarom `identifier` en `metadataPrefix` normaliter voldoende. Het zou niet nodig moeten zijn om een `set` in de URL erbij op te geven. 

Dit tooltje is van oorsprong bedoeld voor het testen van OAI-servers van Adlib en Axiell. Die vereisen een `set` wél. Met het vinkje **set meesturen bij GetRecord** voeg je die toe. Standaard staat het uit, zodat je kunt zien hoe een server op een correct verzoek reageert.

### BaseURL's bewaren

Een BaseURL die een geldig OAI-PMH-antwoord met HTTP 200 geeft, wordt bewaard in `baseurls.json` naast `server.py`. Klik in het BaseURL-veld om uit de lijst te kiezen. De knop **Vergeet** haalt de huidige BaseURL uit de lijst.

`baseurls.json` is een gewone JSON-lijst met teksten, die je met een editor kunt aanpassen of delen. Het bestand ontstaat bij de eerste bewaarde BaseURL. Als je de tool doorgeeft aan anderen, geef dan alleen `server.py`, `index.html` en `style.css` mee, tenzij je ook je eigen lijst wilt delen.

### Spiekbrief

Na een geslaagd antwoord (HTTP 200, geldig OAI-PMH, geen OAI-foutcode) wordt de knop **Voeg URL toe aan spiekbrief** actief. Die bewaart de verzonden URL, met een optionele notitie uit het veld erboven. De spiekbrief is een eenvoudige HTML-pagina met aanklikbare links, gegroepeerd per BaseURL en gesorteerd in de volgorde van de verbs. Een link opent in een nieuw tabblad, waar je browser het XML-antwoord zelf toont.

Open de spiekbrief met **Open spiekbrief** in de tool, of dubbelklik op `spiekbrief.html` naast `server.py`. Dat bestand staat op zichzelf en werkt ook zonder de server, zodat je het kunt doorgeven. De gegevens staan in `spiekbrief.json`. Dezelfde URL wordt maar één keer bewaard, en een nieuwe notitie bij dezelfde URL vervangt de oude. Verwijderen kan door de regel in `spiekbrief.json` uit te halen. De HTML wordt bij de eerstvolgende toevoeging opnieuw gemaakt.

## Bestanden

| Bestand | Inhoud |
|---|---|
| `server.py` | Lokale server: serveert de pagina, haalt OAI-antwoorden op, beheert `baseurls.json` en de spiekbrief |
| `index.html` | De pagina en alle logica |
| `style.css` | De opmaak (donker thema, kleuren zoals de XML-weergave van Firefox) |
| `baseurls.json` | Je bewaarde BaseURL's (wordt zelf aangemaakt) |
| `spiekbrief.json`, `spiekbrief.html` | Je spiekbrief: de gegevens en de aanklikbare pagina (worden zelf aangemaakt) |

## Beperkingen en veiligheid

- Het antwoord wordt niet gevalideerd tegen het OAI-PMH-schema. De tool controleert alleen of het geldige XML is en meldt of het root-element `OAI-PMH` is en of er foutcodes in staan.
- Er wordt alleen met `GET` gewerkt, zoals OAI-PMH dat voorschrijft. Er is een wachttijd van 60 seconden en een grens van 20 MB per antwoord.
- `server.py` haalt elke `http(s)`-URL op die je invult. Dat is bewust, zodat je ook servers op je eigen netwerk of `localhost` kunt testen. 
- `server.py` heeft 4 _endpoints_: `/fetch`, `/baseurls`, `/spiekbrief` en `/spiekbrief.html`. Alle vier accepteren alleen verzoeken met hostnaam `127.0.0.1` of `localhost`. `/fetch`, `/baseurls` en `/spiekbrief` vereisen daarnaast een eigen header die andere websites niet kunnen meesturen. `/spiekbrief.html` toont alleen de spiekbrief en mag geen scripts uitvoeren. **Draai de tool alleen lokaal**. Het tooltje is niet bedoeld om op een gedeelde computer binnen een netwerk te worden gebruikt. 
- De tool stuurt alleen verzoeken naar de BaseURL die je invult, met de `User-Agent` `OAI-tester/1.0`.
- Voor meer informatie over veiligheid zie SECURITY.md, in deze repository.


## Licentie

MIT. Zie [LICENSE](LICENSE).
