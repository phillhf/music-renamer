# Music Renamer auf dem Mac

Von der Installation bis zur Deinstallation. Wie die drei Arbeitsschritte im Programm funktionieren, steht in der [Bedienungsanleitung](Bedienung.md).

## Inhalt

- [Welches Paket brauchst du?](#welches-paket-brauchst-du)
- [Installation](#installation)
- [Erster Start](#erster-start)
- [Deine erste Sammlung aufräumen](#deine-erste-sammlung-aufräumen)
- [Update](#update)
- [Lange Läufe und Ruhezustand](#lange-läufe-und-ruhezustand)
- [Wo liegen die Daten?](#wo-liegen-die-daten)
- [Deinstallation](#deinstallation)
- [Befehlszeile auf dem Mac](#befehlszeile-auf-dem-mac)
- [Wenn etwas nicht klappt](#wenn-etwas-nicht-klappt)

## Welches Paket brauchst du?

Öffne das Apfel-Menü und wähle **Über diesen Mac**.

| Dort steht | Datei |
|---|---|
| Chip: Apple M1, M2, M3 oder neuer | `Music-Renamer-x.y.z-macOS-arm64.dmg` |
| Prozessor: Intel | `Music-Renamer-x.y.z-macOS-intel.dmg` |

## Installation

1. Öffne die [Release-Seite](https://github.com/phillhf/music-renamer/releases/latest), klappe **Assets** auf und lade die passende Datei.
2. Öffne die `.dmg`-Datei per Doppelklick.
3. Ziehe **Music Renamer** im geöffneten Fenster auf den Ordner **Applications**.
4. Wirf das Image im Finder aus.

Die Klangerkennung `fpcalc` und ffmpeg für **Nach MP3 umwandeln** sind bereits enthalten.

## Erster Start

Die App ist nicht von Apple beglaubigt, das würde eine kostenpflichtige Mitgliedschaft erfordern. Deshalb blockiert macOS den ersten Start.

1. Öffne Music Renamer aus dem Programme-Ordner. macOS meldet, dass die App nicht geöffnet werden kann. Klicke auf **Fertig** oder **OK**.
2. Öffne **Systemeinstellungen** → **Datenschutz & Sicherheit**.
3. Scrolle nach unten zu **Sicherheit**. Dort steht ein Hinweis zu Music Renamer. Klicke auf **Trotzdem öffnen**.
4. Bestätige mit deinem Passwort oder Touch ID.

Das ist nur einmal nötig. Klappt es so nicht, entfernst du die Download-Markierung im Terminal:

```bash
xattr -dr com.apple.quarantine "/Applications/Music Renamer.app"
```

Beim ersten Zugriff auf Ordner wie Musik, Dokumente oder externe Laufwerke fragt macOS nach der Erlaubnis. Stimme zu, sonst sieht das Programm keine Dateien. Ändern lässt sich das unter **Systemeinstellungen** → **Datenschutz & Sicherheit** → **Dateien und Ordner**.

Klicke dann bei **Sammlung** auf **Auswählen …** und wähle deinen Musikordner, zum Beispiel `Musik`. Nutze zum Ausprobieren erst einen kleinen Unterordner.

## Deine erste Sammlung aufräumen

Erstelle zuerst eine Sicherung, dann geht es in dieser Reihenfolge:

1. **Dubletten:** Links **1. Dubletten aussortieren** wählen und **2. Prüfen und ausführen** klicken. Prüfe die Liste und klicke auf **Ausgewählte ausführen**. Dubletten liegen danach im Ordner `Dubletten` in deiner Sammlung.
2. **Metadaten:** Mit **Weiter zu Schritt 2** zur nächsten Seite, **Fehlende Cover einbetten** und **Fehlende Songtexte einbetten** ankreuzen, dann **2. Prüfen und ausführen** klicken. Bei großen Sammlungen dauert das lange. Prüfe die Liste und führe sie aus.
3. **Umbenennen:** Mit **Weiter zu Schritt 3** zur nächsten Seite, Zielordner wählen, bei **Ordner** ankreuzen, wie sortiert werden soll, zum Beispiel nach Zeitraum, und **2. Prüfen und ausführen** klicken. Prüfe die neuen Namen und führe sie aus.

Hat etwas nicht gepasst, nimmst du es über **Verlauf** wieder zurück. Alle Optionen erklärt die [Bedienungsanleitung](Bedienung.md).

Zum schnellen Umbenennen einzelner Dateien öffnest du links **Schnell umbenennen** und ziehst sie aus dem Finder ins Fenster.

Die Musikbibliothek der App **Musik** verwaltet ihre Dateien selbst. Bearbeite sie besser nicht direkt, sonst stimmen deren Einträge nicht mehr. Music Renamer ist für normale Ordner gedacht.

## Update

Beim Start prüft das Programm, ob es eine neue Version gibt, und fragt nach. Bestätigst du, läuft alles von selbst, wie unter Windows:

1. Das Programm lädt das Image für deinen Prozessor und prüft die Prüfsumme.
2. Es schließt sich und tauscht die App an ihrem Platz gegen die neue aus. Es entsteht keine zweite Kopie.
3. Die neue Version startet von selbst.

Einstellungen, Treffer, Berichte und Verlauf bleiben erhalten. Die alte App wird erst entfernt, wenn die neue vollständig kopiert ist. Geht dabei etwas schief, bleibt die alte App, wie sie war, und das Image öffnet sich. Dann ziehst du Music Renamer von Hand auf **Applications** und bestätigst das Ersetzen. Was passiert ist, steht in `update-protokoll.txt` im Datenordner.

Von Hand ersetzen musst du auch, wenn die App direkt aus dem Image läuft oder in einem Ordner liegt, in den du nicht schreiben darfst. Das Programm sagt dir das vorher.

## Lange Läufe und Ruhezustand

Große Sammlungen brauchen Tage. Damit der Mac nicht einschläft, startest du im Terminal diesen Befehl und lässt das Fenster offen:

```bash
caffeinate -i
```

Mit Ctrl+C beendest du ihn wieder. Lass ein MacBook am Netzteil, und klappe es nicht zu, wenn kein externer Bildschirm angeschlossen ist.

Im Ruhezustand steht das Programm still, danach läuft es von selbst weiter. Auch nach Abbrechen oder Absturz geht nichts verloren: Starte den Schritt einfach noch einmal.

## Wo liegen die Daten?

Alles liegt unter `~/Library/Application Support/Music Renamer`. Im Finder erreichst du das über **Gehe zu** → **Gehe zum Ordner** und diesen Pfad.

| Ordner oder Datei | Inhalt |
|---|---|
| `berichte` | CSV-Berichte, auch über **Berichte öffnen** erreichbar |
| `data` | Sammlung, gespeicherte Treffer, Änderungsprotokolle |
| `einstellungen.json` | deine Einstellungen, auch ein eigener AcoustID-Key und das Discogs-Token im Klartext |
| `genre-regeln.json` | eigene Genre-Zuordnungen |
| `live-protokoll.txt` | was das Fenster gerade tut, Datei für Datei, für das **Live-Fenster** |

## Deinstallation

1. Lege **Music Renamer** aus dem Programme-Ordner in den Papierkorb.
2. Wenn du auch die Daten entfernen willst, lösche den Ordner `~/Library/Application Support/Music Renamer`.

Deine Musik und der Dubletten-Ordner bleiben unberührt.

## Befehlszeile auf dem Mac

Das Image enthält nur die Version mit Fenster. Die Befehlszeile läuft auf dem Mac aus dem Quellcode, das braucht niemand für die normale Nutzung.

1. Installiere Python 3.13 oder neuer von [python.org](https://www.python.org/downloads/) oder mit [Homebrew](https://brew.sh).
2. Lade auf der [Release-Seite](https://github.com/phillhf/music-renamer/releases/latest) **Source code (zip)** und entpacke die Datei, zum Beispiel in deinen Benutzerordner als `music-renamer`.
3. Wechsle im Terminal in den Ordner:

   ```bash
   cd ~/music-renamer
   ```

4. Lege eine eigene Python-Umgebung an:

   ```bash
   python3 -m venv .venv
   ```

5. Aktiviere sie. Das ist in jedem neuen Terminal nötig:

   ```bash
   source .venv/bin/activate
   ```

6. Installiere die Abhängigkeiten:

   ```bash
   python3 -m pip install -r requirements.txt
   ```

7. Probiere es aus:

   ```bash
   python3 -m musicrenamer --help
   ```

Ein Beispiel:

```bash
python3 -m musicrenamer tags ~/Music/Sammlung --cover --songtexte
```

Alle Befehle stehen in der [Befehlsreferenz](Befehlszeile.md). Für die Klangerkennung installierst du `fpcalc` mit Homebrew:

```bash
brew install chromaprint
```

Für `umwandeln` braucht die Befehlszeile aus dem Quellcode außerdem ffmpeg:

```bash
brew install ffmpeg
```

## Wenn etwas nicht klappt

| Problem | Lösung |
|---|---|
| „Kann nicht geöffnet werden“ | Siehe [Erster Start](#erster-start) |
| „Ist beschädigt“ | macOS meint damit meist die fehlende Beglaubigung. Nutze den `xattr`-Befehl aus [Erster Start](#erster-start). Hilft das nicht, lade die Datei neu |
| Die App startet sofort wieder zu | Prüfe, ob du das richtige Paket für deinen Prozessor hast |
| Sammlung erscheint leer | Erlaube den Zugriff unter **Datenschutz & Sicherheit** → **Dateien und Ordner** |
| Externe Festplatte ist schreibgeschützt | Unter macOS sind NTFS-Laufwerke nur lesbar. Nutze eine Festplatte in APFS oder exFAT |
| Das Update ersetzt die App nicht | Sieh in `update-protokoll.txt` im Datenordner nach. Beende Music Renamer und ziehe es aus dem Image auf **Applications** |
| Es gibt Music Renamer doppelt, etwa „Music Renamer 2“ | Eine ältere Version wurde mit **Beide behalten** kopiert. Lösche die überzählige App, behalte die im Programme-Ordner |

Weitere Hilfe findest du in der [Bedienungsanleitung](Bedienung.md#wenn-etwas-nicht-klappt). Fehler kannst du auf [GitHub melden](https://github.com/phillhf/music-renamer/issues).
