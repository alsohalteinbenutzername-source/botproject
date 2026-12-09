# Printonomy Discord-Bot

Printonomy ist ein Discord-Bot auf Basis von `discord.py`. Er bietet kleine Spiele, Support-Tickets, Fehlerberichte, 3D-Modell-Slicing und -Reparatur sowie eine Suche nach rabattierten 3D-Druck-Produkten. Die Befehle werden global synchronisiert und sind – sofern ein Befehl es nicht einschränkt – in Servern, Bot-DMs und privaten Kanälen verfügbar.

Der Bot sendet keine Druckaufträge an einen Drucker. PrusaSlicer und ADMesh werden lokal auf dem Rechner ausgeführt, auf dem der Bot läuft.

## Funktionen

- **Vier Gewinnt:** Einzelspiel gegen den Bot mit drei Schwierigkeitsstufen.
- **Schiffe versenken:** Einzelspiel auf einem 5×5-Spielfeld gegen zufällige Schüsse des Bots.
- **Minesweeper:** Entweder legt der Benutzer Minen und der Bot löst das Feld, oder der Bot legt Minen und der Benutzer spielt.
- **Support-Tickets:** Private Kanäle mit Kategorieauswahl, Beanspruchen, Schließen und Transkript.
- **Bugberichte:** Modal zum Einreichen eines Fehlerberichts an eine externe API, optional mit Screenshot-/Video-URL.
- **PrusaSlicer:** STL-, 3MF- und OBJ-Dateien slicen und G-Code zurückgeben.
- **Mesh-Vorschau:** STL-, 3MF- und OBJ-Dateien aus vier Ansichten als Bild anzeigen.
- **ADMesh:** STL-Dateien prüfen und reparieren und die reparierte Datei zurückgeben.
- **Kwery-Verkaufssuche:** Google-Shopping-Suche nach rabattierten 3D-Druckern, Filament, Ersatzteilen und Zubehör.
- **Discord-Kontoverknüpfung:** `/profile` prüft über die Website-API, ob das Discord-Konto verknüpft ist.
- **Ping:** Zeigt die aktuelle Bot-Latenz.

`/submit_report`, `/minigame`, `/schedule_print` und `/get_printer_status` sind derzeit Platzhalter. Sie führen keine echte Berichtseinreichung, Minispiel-, Druckplanungs- oder Druckerstatusfunktion aus.

## Voraussetzungen

- Python 3.10 oder neuer. In der Entwicklungsumgebung wird Python 3.15.2 verwendet.
- Discord-Anwendung mit Bot-Token.
- Internetverbindung für Discord und die verwendeten Web-APIs.
- `discord.py`, `aiohttp` und `python-dotenv`; die Versionseinschränkungen stehen in [`requirements.txt`](requirements.txt).
- Für `/preview`: NumPy, Matplotlib, NetworkX und trimesh; Installation über `requirements.txt`.
- Für `/slice`: installierter PrusaSlicer mit den gebündelten Drucker- und Filamentprofilen.
- Für `/repair`: ausführbare ADMesh-Kommandozeilenversion. Das Python-Paket `admesh` allein genügt nicht.
- Für `/sales`: Kwery-API-Schlüssel und ausreichendes API-Guthaben.
- Für `/profile`: eine implementierte HTTPS-Status-API auf der Website.

PrusaSlicer, ADMesh und MSYS2 sind keine Python-Abhängigkeiten und gehören daher nicht in `requirements.txt`.

## Installation

Die folgenden Befehle sind für Windows PowerShell gedacht. Ersetze `<Repository-URL>` durch die Adresse des Git-Repositories:

```powershell
git clone <Repository-URL>
Set-Location botproject
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Lege eine `.env`-Datei im selben Verzeichnis wie `discordbot.py` an:

```dotenv
DISCORD_TOKEN=dein_discord_bot_token

BUG_REPORT_API_URL=https://deine-website.example/api/reports
API_SECRET_KEY=dein_bugreport_api_secret

DISCORD_LINK_STATUS_API_URL=https://deine-website.example/api/bot/discord/link-status
DISCORD_LINK_API_KEY=ein_separater_langer_shared_secret

KWERY_API_KEY=kwy_live_dein_kwery_api_key

PRUSA_SLICER_BIN=C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer-console.exe
PRUSA_PROFILES_DIR=C:\Program Files\Prusa3D\PrusaSlicer\resources\profiles
ADMESH_BIN=C:\Pfad\zu\admesh.exe
```

Nur `DISCORD_TOKEN` wird zum Starten des Bots zwingend benötigt. Die übrigen Einträge sind für die zugehörigen Funktionen erforderlich:

| Variable | Benötigt für | Hinweis |
| --- | --- | --- |
| `DISCORD_TOKEN` | Botstart | Bot-Token aus dem Discord Developer Portal |
| `BUG_REPORT_API_URL` | `/bugreport` | Vollständige URL des Bugreport-Endpunkts |
| `API_SECRET_KEY` | `/bugreport` | Bearer-Secret der Bugreport-API |
| `DISCORD_LINK_STATUS_API_URL` | `/profile` | Vollständige URL des Status-Endpunkts |
| `DISCORD_LINK_API_KEY` | `/profile` | Separater Shared Secret, der auch auf der Website konfiguriert wird |
| `KWERY_API_KEY` | `/sales` | API-Schlüssel aus dem Kwery-Konto |
| `PRUSA_SLICER_BIN` | `/slice` | Optionaler Pfad zur Slicer-EXE; Standardpfade werden gesucht |
| `PRUSA_PROFILES_DIR` | `/slice` | Optionaler Pfad zu PrusaSlicer-`.ini`-Profilen |
| `ADMESH_BIN` | `/repair` | Optionaler Pfad zu `admesh.exe`; alternativ muss `admesh` in `PATH` liegen |

Die `.env`-Datei enthält geheime Zugangsdaten. Sie darf nicht veröffentlicht oder eingecheckt werden; stelle sicher, dass sie in `.gitignore` ausgeschlossen ist. Discord OAuth Client Secrets gehören ausschließlich auf den Website-Server und nicht in diese Datei.

## Discord Developer Portal und Installationen

1. Erstelle eine Anwendung im [Discord Developer Portal](https://discord.com/developers/applications), füge einen Bot hinzu und trage dessen Token als `DISCORD_TOKEN` ein.
2. Aktiviere unter **Installation → Installation Contexts** sowohl **Guild Install** als auch **User Install**. Die Ticketfunktion benötigt Guild Install; User Install wird für die persönlichen App-Installationen unterstützt.
3. Lege unter **Default Install Settings** diese Scopes fest:
   - Guild Install: `bot` und `applications.commands`
   - User Install: `applications.commands`
4. Für den Server-Installationslink werden die Scopes `bot` und `applications.commands` sowie die benötigten Bot-Berechtigungen verwendet.
5. Aktiviere im **Bot**-Bereich den privilegierten **Message Content Intent**, weil `!setup_tickets` ein Prefix-Befehl ist.
6. Die App-Berechtigungen hängen von der Funktion ab. Für Tickets muss der Bot Kanäle verwalten, Nachrichten senden und Embeds anzeigen können. Für `/slice`, `/preview` und `/repair` muss er Dateien anhängen können. Die Ticket-Berechtigungen sind im Abschnitt [Support-Tickets](#support-tickets) aufgelistet.

Der Bot ist in `discordbot.py` für Guild- und User-Installationen sowie für Server, Bot-DMs und private Kanäle eingerichtet. `/ticket` ist davon ausgenommen und funktioniert ausschließlich in einem Server. Beim Start lädt `setup_hook` die vier Cogs und synchronisiert anschließend alle Slash-Commands global. Neue oder geänderte Befehle werden daher nach dem Neustart mit Discord synchronisiert; die Anzeige kann etwas dauern.

## Discord-Konto mit der Website verknüpfen

Der eigentliche OAuth- und Verknüpfungsablauf ist **nicht** in diesem Python-Repository implementiert. Er muss von der Laravel-Website ausgeführt werden. Der Bot enthält nur `/profile`, das den Verknüpfungsstatus abfragt.

### Einrichtung im Developer Portal

- Hinterlege unter **OAuth2 → Redirects** die exakte Callback-URL der Website.
- Die Website benötigt die **Application ID / Client ID** und das **Client Secret**.
- Beide Installationsarten bleiben aktiviert, damit die Website User Install nutzen kann und der Bot weiterhin Serverinstallationen unterstützt.
- Der Website-Autorisierungsfluss verwendet `integration_type=1` und die Scopes `identify applications.commands`.
- Verwende in diesem Website-Fluss **nicht** den Scope `bot`; er würde den Server-Installationsfluss öffnen.

Das Discord Client Secret wird ausschließlich serverseitig in Laravel gespeichert. Laravel muss außerdem einen zufälligen OAuth-`state`-Wert erstellen und beim Callback gegen die Sitzung prüfen, den Authorization Code serverseitig gegen ein Token tauschen, `/users/@me` abrufen und die Discord-ID dem angemeldeten Website-Benutzer zuordnen. Discord-IDs sollten in der Datenbank als String mit eindeutiger Einschränkung gespeichert werden. Die Website muss verhindern, dass dieselbe Discord-ID unbemerkt mit mehreren Konten verknüpft wird.

### Status-Endpunkt für `/profile`

`/profile` sendet einen HTTPS-GET-Request an `DISCORD_LINK_STATUS_API_URL`:

```http
GET /api/bot/discord/link-status?discord_id=123456789012345678
Authorization: Bearer <DISCORD_LINK_API_KEY>
Accept: application/json
```

Die Website muss den Bearer-Schlüssel serverseitig prüfen und nur zurückgeben, ob diese Discord-ID verknüpft ist:

```json
{"linked": true}
```

oder:

```json
{"linked": false}
```

Der Bot erwartet HTTP 200 und ein JSON-Objekt mit einem booleschen Feld `linked`. Die Abfrage hat ein 10-Sekunden-Timeout und einen Cooldown von 10 Sekunden pro Benutzer. Die Antwort wird nur dem aufrufenden Benutzer angezeigt. Der Bot prüft nicht selbst die Laravel-Datenbank und benötigt weder das Discord OAuth Client Secret noch ein Discord OAuth Access Token.

## Spiele

Alle drei Spiele laufen in privaten/ephemeren Antworten. Interaktive Züge können nur vom Benutzer ausgeführt werden, der das Spiel gestartet hat.

### `/connect4`

- Ein Spieler gegen den Bot auf einem senkrechten Spielfeld mit 7 Spalten und 6 Reihen.
- Der Spieler wählt Rot oder Gelb; die Schwierigkeit ist `Easy`, `Medium` oder `Hard` und steht standardmäßig auf `Medium`.
- `Easy` wählt einen zufälligen gültigen Zug. `Medium` und `Hard` verwenden eine Minimax-Suche mit unterschiedlichen Suchtiefen.
- Eine Partie läuft nach 15 Minuten ab. Danach müssen die Buttons nicht mehr verwendet werden; der Spieler startet eine neue Partie.

### `/battleship`

- Einzelspiel auf einem 5×5-Feld.
- Der Bot platziert zufällig zwei Schiffe mit Längen 3 und 2. Der Spieler schießt auf das gegnerische Feld; der Bot antwortet mit zufälligen Schüssen.
- Treffer, Fehlschüsse und eigene Flotte werden im Embed angezeigt. Eine Partie läuft nach 15 Minuten ab.

### `/minesweeper`

Der Befehl verlangt einen Spielmodus und eine Schwierigkeitsstufe (`Easy`, `Medium`, `Hard`):

- **You lay mines · Bot solves:** Der Benutzer gibt in einem Modal genau fünf unterschiedliche Koordinaten von `A1` bis `E5` ein. Der Bot deckt Felder nacheinander auf. Bei `Hard` wertet er mögliche Minenbelegungen aus; bei einfacheren Stufen verwendet er einfachere Deduktion bzw. Zufall. Trifft der Bot eine Mine, gewinnt der Spieler; räumt er alle sicheren Felder auf, gewinnt der Bot.
- **Bot lays mines · You solve:** Der Bot legt abhängig von der Schwierigkeit 4, 5 oder 7 Minen auf ein 5×5-Feld. Der erste Klick ist sicher; zusammenhängende leere Bereiche werden automatisch aufgedeckt. Der Spieler gewinnt, wenn alle sicheren Felder aufgedeckt sind. Eine Runde endet nach 5 Minuten.

## Support-Tickets

Die Ticketfunktion ist für **einen Server** konfiguriert. Rolle, Ticket-Kategorie und Transkriptkanal sind als Konstanten am Anfang von `cogs/tickets.py` hinterlegt:

| Konstante | Derzeit hinterlegte ID |
| --- | ---: |
| `STAFF_ROLE_ID` | `1580151769336643705` |
| `TICKET_CATEGORY_ID` | `1580151573504458772` |
| `TRANSCRIPT_CHANNEL_ID` | `1580151671181549669` |

Wenn Discord-Ressourcen geändert werden, müssen die entsprechenden IDs im Code angepasst werden. Die drei Kategorien sind **General Support**, **Billing** und **Player Report**.

### Ticketablauf

1. Ein Benutzer führt `/ticket` im Server aus. Alternativ kann ein Administrator `!setup_tickets` ausführen, um ein dauerhaftes Ticket-Panel zu posten.
2. Der Benutzer wählt eine Kategorie und füllt ein Modal mit Betreff (maximal 100 Zeichen) und Beschreibung (maximal 1.000 Zeichen) aus.
3. Der Bot erstellt einen privaten Textkanal unter der konfigurierten Kategorie. Sichtbar sind der Ticket-Ersteller, die Support-Rolle und der Bot. Ein Benutzer kann pro Server nur ein offenes Ticket haben.
4. Supportmitglieder oder Administratoren können **Claim Ticket** betätigen. Der Claim wird im Channel-Thema gespeichert und bleibt dadurch nach einem Bot-Neustart erhalten.
5. Der Ticket-Ersteller oder Supportpersonal kann **Close & Save Transcript** betätigen. Der Bot speichert ein Texttranskript im konfigurierten Transkriptkanal und löscht anschließend den Ticketkanal.

Das Transkript enthält höchstens die letzten 1.000 Nachrichten, deren Text, Embed-Titel/-Beschreibungen/-Felder sowie Namen und URLs angehängter Dateien. Die Dateiinhalte selbst werden nicht in das Texttranskript kopiert. Kann der Bot das Transkript nicht speichern, bleibt der Ticketkanal geöffnet.

### Berechtigungen

- Der Bot benötigt **Manage Channels**, um Ticketkanäle zu erstellen und zu löschen.
- Im Kanal, in dem das Panel gepostet wird, benötigt er **Send Messages** und **Embed Links**.
- Im Transkriptkanal benötigt er **Send Messages** und **Attach Files**. Der Kanal sollte nur für Supportpersonal zugänglich sein.
- Der Ticket-Ersteller und die Support-Rolle benötigen im Ticketkanal **View Channel**, **Send Messages**, **Read Message History** und **Attach Files**.
- Der Bot benötigt im Ticketkanal Sicht-, Sende-, Verlaufs-, Kanalverwaltungs-, Datei- und Embed-Berechtigungen.
- `!setup_tickets` kann nur ein Serveradministrator verwenden; dafür muss der Message Content Intent im Portal aktiviert sein.

## PrusaSlicer und `/slice`

PrusaSlicer muss auf dem Bot-Host installiert sein. Unter Windows erkennt der Bot eine Standardinstallation unter `C:\Program Files\Prusa3D\PrusaSlicer` automatisch. Er sucht außerdem nach den gebündelten Profilen unter `resources\profiles`. Die optionalen Variablen `PRUSA_SLICER_BIN` und `PRUSA_PROFILES_DIR` überschreiben bzw. ergänzen die Suche. Nach einer Änderung muss der Bot neu gestartet werden, weil Installation und Profile beim Laden des Cogs eingelesen werden.

Der Cog liest die Hersteller-`.ini`-Profile für Drucker, Filament und Druckprozess ein und löst `inherits`-Verknüpfungen auf. Es werden FFF-Drucker angeboten. Die Filament-Autovervollständigung bevorzugt den Hersteller des gewählten Druckers und generische Profile. Sie garantiert jedoch nicht, dass jede mögliche Drucker-/Filamentkombination technisch kompatibel ist.

`/slice` akzeptiert `.stl`, `.3mf` und `.obj`. Der Befehl enthält:

| Option | Verhalten |
| --- | --- |
| `model` | Hochzuladende Modelldatei; kein zusätzliches botseitiges Eingabelimit |
| `printer` | Druckerprofil aus der Autovervollständigung |
| `filament` | Filamentprofil aus der Autovervollständigung |
| `layer_height` | 0,05–0,60 mm; Standard 0,20 mm |
| `infill` | 0–100 Prozent; Standard 15 Prozent |
| `supports` | Aktiviert automatische Stützstrukturen |

Der Bot erstellt eine temporäre Profilkonfiguration, lädt die Datei in ein temporäres Verzeichnis und startet PrusaSlicer mit `--export-gcode`. Die Profilreihenfolge ist Drucker, passendes Druckprozessprofil (mit möglichst ähnlicher Schichthöhe), dann Filament. Es läuft immer nur ein Slicing-Auftrag gleichzeitig; pro Benutzer gilt zusätzlich ein Cooldown von 15 Sekunden. Ein Auftrag wird nach 180 Sekunden beendet. Temporäre Dateien werden nach dem Auftrag entfernt.

Die Antwort ist privat und enthält G-Code sowie – soweit im G-Code vorhanden – geschätzte Druckzeit, Filamentgewicht, Filamentlänge und Kosten. Fehlende Werte werden als unbekannt angezeigt. Übersteigt der G-Code 25 MiB, versucht der Bot, ihn als ZIP zurückzugeben. Auch die ZIP-Datei muss höchstens 25 MiB groß sein. Der Bot sendet keine Druckdaten an einen Drucker.

In Serverkanälen benötigt der Bot zum Antworten **Send Messages**, **Embed Links** und **Attach Files**. Zusätzlich gelten die Discord-eigenen Upload- und Interaktionslimits.

## 3D-Mesh-Vorschau und `/preview`

`/preview` nimmt dieselben Formate wie `/slice` an: `.stl`, `.3mf` und `.obj`. Der Bot rendert das Mesh CPU-basiert in einer privaten PNG-Antwort mit vier gleichmäßig verteilten Ansichten (Front, rechts, hinten und links). Es wird keine installierte Slicer-Anwendung und keine Grafikkarte benötigt.

Die Rendering-Abhängigkeiten NumPy, Matplotlib, NetworkX, trimesh und fast-simplification werden mit `python -m pip install -r requirements.txt` installiert. Pro Benutzer gilt ein Cooldown von 10 Sekunden, und der Bot verarbeitet jeweils nur eine Vorschau gleichzeitig. Meshes mit bis zu 2 Millionen Flächen werden angenommen; für die Darstellung werden Meshes über 150.000 Flächen automatisch vereinfacht. Diese Vereinfachung betrifft nur das Vorschaubild, nicht die hochgeladene Datei. Ein Renderauftrag wird nach 90 Sekunden beendet; ein bereits laufender CPU-Render wird im Hintergrund zu Ende geführt, bevor der nächste beginnt.

In Serverkanälen benötigt der Bot **Send Messages**, **Embed Links** und **Attach Files** für die Antwort.

## ADMesh und `/repair`

`/repair` benötigt das eigenständige ADMesh-Kommandozeilenprogramm. Der Bot sucht nach `admesh` im `PATH` oder verwendet `ADMESH_BIN`. Wird das Programm beim Start nicht gefunden, bleibt der Bot betriebsfähig, aber `/repair` meldet, dass die Funktion nicht verfügbar ist.

### ADMesh unter Windows mit MSYS2 bauen

1. Installiere [MSYS2](https://www.msys2.org/) und öffne das Terminal **MSYS2 UCRT64**.
2. Aktualisiere die Paketdatenbank und installiere Compiler und Build-Werkzeuge:

```bash
pacman -Syu
```

Falls MSYS2 sich beendet oder einen Neustart verlangt, öffne UCRT64 erneut und führe dann aus:

```bash
pacman -S --needed base-devel mingw-w64-ucrt-x86_64-toolchain mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-make git
```

3. Klone und baue ADMesh im UCRT64-Terminal:

```bash
cd /c/Users/<Benutzername>/Documents
git clone https://github.com/admesh/admesh.git
cd admesh
cmake -S . -B build -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release
cmake --build build
./build/admesh.exe --help
```

4. Trage den Pfad zur erzeugten `admesh.exe` in die `.env` des Bots ein:

```dotenv
ADMESH_BIN=C:\Users\<Benutzername>\Documents\admesh\build\admesh.exe
```

5. Falls Windows beim Start fehlende Runtime-DLLs meldet, ergänze `C:\msys64\ucrt64\bin` im Windows-`PATH`. Starte den Bot nach der Installation oder Pfadänderung neu.

Der PyPI-Befehl `pip install admesh` installiert Python-Bindings und ist nicht das Programm, das dieser Bot startet. ADMesh liest für diesen Befehl nur STL-Dateien. Der Bot verwendet ADMeshs Standard-Reparaturprüfungen, schreibt eine binäre STL-Datei und erlaubt jeweils nur einen Auftrag. Nach 180 Sekunden wird ein Auftrag beendet. Es gibt kein separates Eingabegrößenlimit im Bot; eine Ausgabedatei über 25 MiB wird zunächst gezippt. Die endgültige Datei muss in Discords 25-MiB-Ausgabelimit passen.

Automatische Reparaturen können Geometrie verändern oder fehlende Flächen ergänzen. Prüfe das Ergebnis vor dem Druck sorgfältig. Der Bot benötigt zum Antworten **Send Messages** und **Attach Files**.

## Kwery-Shopping-API und `/sales`

Erstelle einen API-Schlüssel im Kwery-Dashboard und setze ihn als `KWERY_API_KEY`. Der Bot ruft `https://api.kwery.co/job` mit Bearer-Authentifizierung auf. `/sales` verwendet die Quelle `google`, den Schlüsseltyp `term` und das Thema `search`.

Die Kategorien erzeugen diese Suchbegriffe:

| Auswahl | Basisbegriff |
| --- | --- |
| 3D printers | `3D printer` |
| Filament | `3D printer filament` |
| Printer parts | `3D printer parts` |
| Accessories | `3D printing accessories` |

Ein optionaler Suchtext (höchstens 80 Zeichen) wird zwischen Kategoriebegriff und `sale` eingefügt, z. B. `3D printer Prusa sale`. Die Länderoptionen sind Deutschland (`de`, EUR), Österreich (`at`, EUR), Schweiz (`ch`, CHF), Vereinigtes Königreich (`uk`, GBP) und USA (`us`, USD).

Min- und Maximalpreis müssen zwischen 0 und 50.000 liegen; der Minimalpreis darf den Maximalpreis nicht überschreiten. Das Preislimit wird auf den aktuellen Angebotspreis angewendet. Als rabattiert gilt ein Ergebnis, wenn Kwery `on_sale` meldet, ein Promotion-Text vorhanden ist oder ein höherer `old_price` als der aktuelle Preis zurückgegeben wird. Ergebnisse werden aufsteigend nach Preis sortiert und höchstens sechs werden angezeigt. Der Bot sendet das Embed privat.

Der Bot fordert bei Kwery eine maximal 20 Minuten alte zwischengespeicherte Antwort an (`max_age=1200`), wartet zunächst bis zu 60 Sekunden und pollt anschließend einen laufenden Auftrag. Es können Kwery-Credits für neue Live-Abfragen verbraucht werden; die Abrechnung und Verfügbarkeit hängen vom Kwery-Konto und dessen Quellen-/Länderfreigaben ab. Pro Benutzer gilt ein Cooldown von 30 Sekunden, und der Bot verarbeitet höchstens zwei Verkaufssuchen gleichzeitig. Ein fehlender oder ungültiger Schlüssel, aufgebrauchte Credits, eine nicht freigegebene Quelle/ein nicht freigegebenes Land oder ein Kwery-Ausfall verhindern die Suche.

Siehe [Kwery API-Referenz](https://docs.kwery.co/api-reference) und [Kwery Quickstart](https://docs.kwery.co/guides/getting-started).

## Bugreport-API und `/bugreport`

`/bugreport` öffnet ein Modal mit:

- Zusammenfassung/Titel: erforderlich, höchstens 100 Zeichen
- Beschreibung: erforderlich, höchstens 1.000 Zeichen
- Reproduktionsschritte: optional, höchstens 1.000 Zeichen
- Screenshot/Video: optionaler Discord-Anhang; an die API wird dessen URL übergeben

Nach dem Absenden sendet der Bot einen JSON-POST an `BUG_REPORT_API_URL` mit `Authorization: Bearer <API_SECRET_KEY>`. Das JSON enthält `reporter_id`, `reporter_name`, `title`, `description`, `steps_to_reproduce`, `guild_id` und `screenshot_url`. In DMs ist `guild_id` der Textwert `DM`. HTTP 200 oder 201 gilt als Erfolg. Fehlende Konfiguration, andere HTTP-Statuscodes oder Netzwerkfehler führen zu einer privaten Fehlermeldung. Der externe API-Endpunkt und dessen Datenbankspeicherung sind nicht Bestandteil dieses Repositorys.

`/submit_report` ist davon unabhängig und zeigt derzeit nur eine Bestätigung an; es sendet keinen Bericht an die API.

## Slash- und Prefix-Befehle

| Befehl | Parameter | Beschreibung |
| --- | --- | --- |
| `/connect4` | `color`, optionale `difficulty` | Vier Gewinnt gegen den Bot |
| `/battleship` | keine | Schiffe versenken gegen den Bot |
| `/minesweeper` | `mode`, `difficulty` | Minesweeper in einem der zwei Spielmodi |
| `/ticket` | keine | Ticket-Kategorie auswählen und privates Ticket starten; nur in Servern |
| `/slice` | `model`, `printer`, `filament`, optionale Slicing-Einstellungen | Modell slicen und G-Code erhalten |
| `/preview` | `model` | STL-, 3MF- oder OBJ-Mesh aus vier Blickwinkeln als Bild anzeigen |
| `/repair` | `model` | STL-Datei mit ADMesh reparieren |
| `/sales` | `category`, `min_price`, `max_price`, `country`, optional `search` | Rabattierte 3D-Druck-Produkte suchen |
| `/profile` | keine | Verknüpfungsstatus des Discord-Kontos prüfen |
| `/ping` | keine | Bot-Latenz anzeigen |
| `/bugreport` | optionaler `screenshot`-Anhang | Fehlerbericht-Modal öffnen |
| `/submit_report` | keine | Platzhalter-Bestätigung |
| `/minigame` | keine | Platzhalter |
| `/schedule_print` | keine | Platzhalter |
| `/get_printer_status` | keine | Platzhalter |

Zusätzlich gibt es den Prefix-Befehl `!setup_tickets`. Er ist nur in einem Server verfügbar und erfordert Administratorrechte.

## Start und Betrieb

Aktiviere die virtuelle Umgebung, wechsle in das Projektverzeichnis und starte:

```powershell
python discordbot.py
```

Beim Start wird `.env` aus dem Verzeichnis der Bot-Datei geladen. Der Bot lädt die Extensions `cogs.tickets`, `cogs.slicer`, `cogs.mesh_preview`, `cogs.repair` und `cogs.shoppingapi`, öffnet eine gemeinsam genutzte HTTP-Sitzung und synchronisiert anschließend Slash-Commands global. Nach erfolgreicher Anmeldung wird die Bot-Präsenz auf „Testing /ping“ gesetzt. Für den Bot-Token wird `DISCORD_TOKEN` benötigt.

PrusaSlicer- und ADMesh-Pfade/Profile werden beim Laden der jeweiligen Cogs erkannt. Installiere oder konfiguriere diese Programme vor dem Start bzw. starte den Bot nach Änderungen neu. API-Schlüssel und Endpunkt-URLs werden beim Aufruf der jeweiligen Funktion aus den Umgebungsvariablen gelesen.

## Fehlerbehebung

| Problem | Mögliche Ursache | Lösung |
| --- | --- | --- |
| Bot startet nicht und `DISCORD_TOKEN` fehlt | `.env` fehlt, liegt nicht neben `discordbot.py` oder enthält keinen Bot-Token | Pfad und Variablennamen prüfen |
| Slash-Command erscheint nicht | Discord-Synchronisierung noch nicht abgeschlossen oder falsche Installationsart | Bot neu starten, kurz auf globale Synchronisierung warten und Installationskontexte/Scopes prüfen |
| `!setup_tickets` reagiert nicht | Message Content Intent im Portal deaktiviert oder Benutzer ist kein Serveradministrator | Intent aktivieren und mit Administratorrechten ausführen |
| `/ticket` kann keine Kanäle erstellen | Falsche hardcodierte IDs oder fehlende Kanalberechtigungen | Rollen-, Kategorie- und Transkriptkanal-IDs sowie Botberechtigungen in `cogs/tickets.py` prüfen |
| `/slice` meldet, PrusaSlicer sei nicht verfügbar | EXE oder Profilverzeichnis nicht gefunden | Installation prüfen, `PRUSA_SLICER_BIN`/`PRUSA_PROFILES_DIR` setzen und Bot neu starten |
| `/preview` lehnt das Modell ab | Ungültiges/leeres Mesh oder mehr als 2 Millionen Flächen | Datei in einem 3D-Programm prüfen oder ein weniger detailliertes Modell exportieren |
| PrusaSlicer schlägt beim Profil fehl | Ungültige/unpassende Profilkombination oder unlesbare Modelldatei | Drucker-/Filamentvorschläge verwenden und Datei in PrusaSlicer prüfen |
| `/repair` ist nicht verfügbar oder EXE startet nicht | ADMesh fehlt, `ADMESH_BIN` falsch oder MinGW-Runtime-DLLs fehlen | `admesh.exe` testen, Pfad prüfen und ggf. UCRT64-Binärpfad in Windows-`PATH` aufnehmen |
| `/sales` meldet Authentifizierungs- oder Guthabenfehler | `KWERY_API_KEY` falsch/fehlt oder Kwery-Credits aufgebraucht | Schlüssel im Dashboard prüfen und Kontostand/Quellenfreigabe kontrollieren |
| `/profile` kann Status nicht ermitteln | Website-Endpunkt nicht erreichbar, Schlüssel falsch oder Antwortformat fehlerhaft | HTTPS-URL, Shared Secret und Antwort `{"linked": true/false}` prüfen |
| `/bugreport` ist nicht verfügbar | Bugreport-URL oder Secret fehlt oder die Website-API antwortet nicht mit 200/201 | `BUG_REPORT_API_URL`, `API_SECRET_KEY` und Website-Protokolle prüfen |

## Sicherheit und Grenzen

- Bot-Token, Kwery-Schlüssel, API-Secrets und Shared Secrets bleiben serverseitig in Umgebungsvariablen. Sie gehören weder in Quellcode, Screenshots, öffentliche Dokumentation noch ins Frontend.
- Prüfe vor jedem Commit, dass `.env` nicht versioniert wird. Wurde ein echter Schlüssel veröffentlicht, rotiere ihn beim zuständigen Dienst.
- Der Discord OAuth Client Secret wird ausschließlich auf dem Laravel-Server benötigt. Dieses Python-Projekt implementiert nicht den OAuth-Callback oder das Datenbankmodell der Website.
- `/profile` vertraut auf die HTTPS-Status-API der Website. Diese sollte nur den Link-Status zurückgeben und den Shared Secret prüfen.
- `/sales` kann bei Live-Ergebnissen Kwery-Credits verbrauchen; die Abfrage kann eine zwischengespeicherte Antwort liefern.
- Hochgeladene Slicing- und Reparaturdateien werden vorübergehend lokal verarbeitet und nach Abschluss aus dem temporären Arbeitsverzeichnis entfernt. Eingaben haben kein zusätzliches Größenlimit im Bot; Discord-Limits gelten weiterhin.
- Automatische Mesh-Reparatur und Slicing-Ergebnisse sollten vor einer realen Fertigung geprüft werden.
- Tickets sind über die derzeit hardcodierten Discord-IDs an eine Serverkonfiguration gebunden. Der Transkriptkanal sollte nur für berechtigtes Supportpersonal sichtbar sein.

## Referenzen

- [Discord Developer Portal](https://discord.com/developers/applications)
- [Discord OAuth2-Dokumentation](https://discord.com/developers/docs/topics/oauth2)
- [Kwery API-Referenz](https://docs.kwery.co/api-reference)
- [PrusaSlicer](https://www.prusa3d.com/page/prusaslicer_424/)
- [ADMesh-Quellcode und Build-Anleitung](https://github.com/admesh/admesh)
- [MSYS2](https://www.msys2.org/)
