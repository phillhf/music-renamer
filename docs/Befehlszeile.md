# Befehlszeile

Alle Befehle und Optionen von Music Renamer an einem Ort. Die Bedienung mit Fenster steht in der [Bedienungsanleitung](Bedienung.md).

## Inhalt

- [So rufst du das Programm auf](#so-rufst-du-das-programm-auf)
- [Die Grundregel: Vorschau, dann --apply](#die-grundregel-vorschau-dann---apply)
- [Übersicht aller Befehle](#übersicht-aller-befehle)
- [dubletten](#dubletten)
- [tags](#tags)
- [genres](#genres)
- [umbenennen](#umbenennen)
- [umwandeln](#umwandeln)
- [undo](#undo)
- [vergessen](#vergessen)
- [update](#update)
- [Key und Token](#key-und-token)
- [Der komplette Ablauf für eine Sammlung](#der-komplette-ablauf-für-eine-sammlung)
- [Lange Läufe](#lange-läufe)
- [Dateien und Berichte](#dateien-und-berichte)
- [Unterschiede zum Fenster](#unterschiede-zum-fenster)

## So rufst du das Programm auf

| System | Aufruf | Einrichtung |
|---|---|---|
| Debian, Ubuntu | `music-renamer-cli` | Paket `music-renamer-cli`, siehe [Linux](Linux.md) |
| Windows | `music-renamer-cli` | Option **Befehlszeile hinzufügen** im Setup, siehe [Windows](Windows.md#befehlszeile-unter-windows) |
| macOS | `python3 -m musicrenamer` | nur aus dem Quellcode, siehe [macOS](macOS.md#befehlszeile-auf-dem-mac) |

Das Image für macOS enthält nur die Version mit Fenster. In dieser Anleitung steht überall `music-renamer-cli`. Auf dem Mac ersetzt du das durch den Aufruf aus der Tabelle, Optionen und Verhalten sind gleich.

Hilfe direkt im Terminal gibt es zu jedem Befehl, mit Beispielen und einem Link auf diese Anleitung:

```bash
music-renamer-cli --help
```

```bash
music-renamer-cli tags --help
```

## Die Grundregel: Vorschau, dann --apply

**Ohne `--apply` wird nichts an deiner Musik geändert.** Das Programm schreibt nur einen Bericht, den du prüfen kannst.

**Mit `--apply` wird sofort ausgeführt.** Anders als im Fenster gibt es keine Prüfansicht und keine Rückfrage. Sieh dir also vorher immer den Bericht an.

Pfade mit Leerzeichen und Muster gehören in Anführungszeichen:

```bash
music-renamer-cli tags "/mnt/nas/Meine Musik"
```

## Übersicht aller Befehle

| Befehl | Wirkung |
|---|---|
| `dubletten ORDNER` | findet Dubletten und verschiebt sie mit `--apply` |
| `tags ORDNER` | sucht Metadaten und schreibt sie mit `--apply` |
| `genres ORDNER` | listet alle Genres und fasst sie mit `--zusammenfassen` und `--apply` zusammen |
| `umbenennen ORDNER` | benennt und sortiert Dateien mit `--apply` |
| `umwandeln ORDNER oder DATEIEN` | wandelt Audiodateien mit `--apply` nach MP3 um, Videos bleiben liegen |
| `undo` | nimmt den letzten ausgeführten Schritt zurück |
| `vergessen` | löscht gespeicherte Suchergebnisse, um von vorn zu beginnen |
| `update` | prüft, ob es eine neue Version gibt |

| Option | Befehl | Wirkung |
|---|---|---|
| `--apply` | `dubletten`, `tags`, `genres`, `umbenennen`, `umwandeln` | führt die Änderungen wirklich aus |
| `--ziel ORDNER` | `dubletten` | anderer Zielordner statt `<Sammlung>/Dubletten` |
| `--klang` | `dubletten` | vergleicht am Klang, langsam |
| `--aehnlich` | `dubletten` | verschiebt auch ähnliche Treffer |
| `--ueberschreiben` | `tags` | ersetzt auch vorhandene Tags |
| `--limit N` | `tags` | bearbeitet nur die ersten N Dateien |
| `--genauigkeit WERT` | `tags` | Mindestwert der Klangerkennung |
| `--cover` | `tags` | bettet fehlende Cover ein |
| `--songtexte` | `tags` | bettet fehlende Songtexte ein |
| `--genres` | `tags` | vereinheitlicht Genres |
| `--zusammenfassen "A, B=ZIEL"` | `genres` | macht aus A und B das Genre ZIEL, mehrfach möglich |
| `--muster MUSTER` | `umbenennen` | Aufbau von Dateiname und Ordnern |
| `--ziel ORDNER` | `umbenennen` | verschiebt alle benennbaren Dateien in diesen Ordner |
| `--zeitraum N` | `umbenennen` | Jahre je `{zeitraum}`, Standard 5 |
| `--qualitaet WERT` | `umwandeln` | `v0` (Standard), `320`, `256` oder `192` |
| `--ziel ORDNER` | `umwandeln` | legt die MP3s in diesen Ordner, mit denselben Unterordnern; die Originale bleiben, wo sie sind |
| `--originale-behalten` | `umwandeln` | lässt die Originale liegen, statt sie zu verschieben |
| `-h`, `--help` | alle | zeigt die Hilfe |

## dubletten

Findet doppelte Dateien. Die beste Datei jeder Gruppe bleibt liegen, die anderen wandern in einen Ordner. Gelöscht wird nichts.

```bash
music-renamer-cli dubletten ORDNER [--apply] [--klang] [--aehnlich] [--ziel ZIELORDNER]
```

| Option | Bedeutung |
|---|---|
| ohne Option | findet nur exakte Dubletten: gleiche Audiodaten, auch bei anderen Tags oder Namen |
| `--klang` | findet zusätzlich dieselbe Aufnahme in anderer Bitrate oder anderem Format. Jede Datei wird einmal analysiert, etwa eine Sekunde je Datei. Einen Key braucht das nicht, aber `fpcalc` |
| `--aehnlich` | verschiebt auch Treffer mit gleichem Interpret und Titel und höchstens 2 Sekunden Längenunterschied. Ohne die Option stehen sie nur als „nur gemeldet“ im Bericht |
| `--ziel ORDNER` | anderer Zielordner, Standard ist `<Sammlung>/Dubletten` |

Behalten wird die Datei mit der höchsten Bitrate. Danach zählen in dieser Reihenfolge: kein Kopie-Name wie `Song (2)` oder `Song - Kopie`, mehr gefüllte Tags, kürzerer Pfad.

Lege einen eigenen Zielordner mit `--ziel` außerhalb der Sammlung an. Nur `<Sammlung>/Dubletten` wird von den anderen Schritten automatisch ausgelassen.

**Beispiele**

Nur nachsehen:

```bash
music-renamer-cli dubletten ~/Musik
```

Exakte Dubletten verschieben:

```bash
music-renamer-cli dubletten ~/Musik --apply
```

Am Klang vergleichen, erst als Vorschau:

```bash
music-renamer-cli dubletten ~/Musik --klang
```

Am Klang vergleichen und auch ähnliche Treffer in einen eigenen Ordner verschieben:

```bash
music-renamer-cli dubletten ~/Musik --klang --aehnlich --ziel ~/Dubletten --apply
```

Bericht: `dubletten.csv`.

## tags

Sucht online nach Metadaten und ergänzt sie. Standardmäßig werden nur leere Felder und Platzhalter wie „Track 01“ gefüllt.

```bash
music-renamer-cli tags ORDNER [--apply] [--cover] [--songtexte] [--genres] [--ueberschreiben] [--genauigkeit WERT] [--limit N]
```

| Option | Bedeutung |
|---|---|
| `--cover` | bettet fehlende Cover ein. Vorhandene bleiben |
| `--songtexte` | bettet fehlende Songtexte ein. Vorhandene bleiben |
| `--genres` | führt Genres wie „Synth-Pop“ auf eine kurze Liste zurück, auch bei schon getaggten Dateien |
| `--ueberschreiben` | ersetzt auch vorhandene Tags durch die gefundenen. Cover und Songtexte bleiben trotzdem |
| `--genauigkeit WERT` | Mindestwert der Klangerkennung: `streng` (95 %), `normal` (85 %, Standard), `locker` (70 %) oder eine Zahl von 1 bis 100, zum Beispiel `92` oder `92,5`. Der Wert gilt nur für die Klangerkennung, nicht für die Suche über den Namen, dort gelten fest 85 % |
| `--limit N` | nimmt nur die ersten N Dateien, zum Ausprobieren |

Die Vorschau sucht bereits online und speichert jeden Treffer. Sie kann also lange dauern, aber der Lauf mit `--apply` danach nutzt die Treffer und ist schnell. Cover und Songtexte werden erst bei `--apply` geladen.

**Beispiele**

Mit 50 Dateien ausprobieren:

```bash
music-renamer-cli tags ~/Musik --limit 50
```

Vorschau für die ganze Sammlung:

```bash
music-renamer-cli tags ~/Musik --cover --songtexte
```

Ausführen, mit denselben Optionen:

```bash
music-renamer-cli tags ~/Musik --cover --songtexte --apply
```

Alles nutzen, mit strenger Klangerkennung:

```bash
music-renamer-cli tags ~/Musik --cover --songtexte --genres --genauigkeit streng --apply
```

Vorhandene Tags ersetzen, nur mit Vorsicht:

```bash
music-renamer-cli tags ~/Musik --ueberschreiben
```

Berichte: `tags-vorschau.csv` zeigt alle geplanten Änderungen, `nicht-gefunden.csv` alle Dateien ohne sicheren Treffer.

Eigene Genre-Zuordnungen stehen in der Datei `genre-regeln.json` im [Datenordner](#dateien-und-berichte). Über die Befehlszeile wird sie nicht von selbst angelegt, du erstellst sie bei Bedarf so:

```json
{
  "neue deutsche welle": "Pop",
  "krautrock": "Rock"
}
```

## genres

Zeigt, welche Genres die Sammlung hat und wie viele Dateien jeweils, und fasst zusammengehörige Genres zusammen.

```bash
music-renamer-cli genres ORDNER [--apply] [--zusammenfassen "GENRE, GENRE=ZIEL"]
```

| Option | Wirkung |
|---|---|
| `--zusammenfassen "A, B=ZIEL"` | macht aus den Genres A und B das Genre ZIEL. Groß- und Kleinschreibung zählt nicht. Mehrfach möglich |
| `--apply` | schreibt das neue Genre in die Dateien und speichert die Zuordnungen in `genre-regeln.json` |

**Beispiele**

Alle Genres auflisten:

```bash
music-renamer-cli genres ~/Musik
```

Ausgabe, die häufigsten zuerst:

```
    812  Hip-Hop
    220  House  →  Techno
     96  Dubstep  →  Techno
```

Erst ansehen, was sich ändern würde, dann ausführen:

```bash
music-renamer-cli genres ~/Musik --zusammenfassen "Dubstep, House=Techno" --zusammenfassen "Deutschrap=Hip-Hop"
```

```bash
music-renamer-cli genres ~/Musik --zusammenfassen "Dubstep, House=Techno" --zusammenfassen "Deutschrap=Hip-Hop" --apply
```

Gespeicherte Zuordnungen gelten auch später: `genres ~/Musik --apply` ohne `--zusammenfassen` wendet sie auf neu hinzugekommene Dateien an. Zurücknehmen geht mit `undo`. Bericht: `genres.csv`.

## umbenennen

Benennt Dateien nach ihren Tags und sortiert sie auf Wunsch in Ordner.

```bash
music-renamer-cli umbenennen ORDNER [--apply] [--muster "MUSTER"] [--zeitraum N] [--ziel ZIELORDNER]
```

| Option | Bedeutung |
|---|---|
| `--muster "MUSTER"` | Aufbau von Dateiname und Ordnern, siehe unten |
| `--zeitraum N` | wie viele Jahre `{zeitraum}` zusammenfasst, 1 bis 100, Standard 5. Mit 5 wird 1983 zu `1980 - 1984`, mit 10 zu `1980 - 1989` |
| `--ziel ORDNER` | verschiebt alle Dateien mit Interpret und Titel in diesen Ordner, nach dem Muster sortiert. Dateien ohne Interpret oder Titel bleiben in der Sammlung. Ohne die Option bleibt alles in der Sammlung |

Verfügbare Platzhalter:

| Platzhalter | Inhalt | Wenn er fehlt |
|---|---|---|
| `{artist}` | Interpret | Datei wird übersprungen |
| `{title}` | Titel | Datei wird übersprungen |
| `{album}` | Album | wird zu „Unbekanntes Album“ |
| `{albumartist}` | Album-Interpret | nimmt `{artist}` |
| `{year}` | Jahr, nur die Jahreszahl | bleibt leer, als Ordner „Unbekanntes Jahr“ |
| `{genre}` | Genre, bei mehreren wie „Hip-Hop; Rap“ das erste | wird zu „Unbekanntes Genre“ |
| `{disc}` | CD-Nummer, zum Beispiel `2` | bleibt leer |
| `{label}` | Label | bleibt leer, als Ordner „Unbekanntes Label“ |
| `{zeitraum}` | Zeitraum aus dem Jahr, zum Beispiel `1980 - 1984` | wird zu „Unbekanntes Jahr“ |
| `{jahrzehnt}` | Jahrzehnt, zum Beispiel `1980er` | wird zu „Unbekanntes Jahr“ |
| `{buchstabe}` | Anfangsbuchstabe des Album-Interpreten, „The Who“ unter `W`, Ziffern unter `#` | – |
| `{track}` | Tracknummer, immer zweistellig: `03` | bleibt leer |

Ein `/` im Muster erzeugt Ordner, dann wird die **ganze Sammlung** ab dem angegebenen Ordner neu sortiert und leere Ordner werden entfernt. Ohne `/` bleibt jede Datei in ihrem Ordner, Standard ist `{artist} - {title}`.

| Muster | Ergebnis |
|---|---|
| `{artist} - {title}` | `Queen - Bohemian Rhapsody.mp3` |
| `{track} - {title}` | `11 - Bohemian Rhapsody.mp3` |
| `{artist}/{album}/{track} - {title}` | `Queen/A Night at the Opera/11 - Bohemian Rhapsody.mp3` |
| `{albumartist}/{year} - {album}/{track} - {title}` | `Queen/1975 - A Night at the Opera/11 - Bohemian Rhapsody.mp3` |
| `{genre}/{albumartist}/{album}/{track} - {title}` | `Rock/Queen/A Night at the Opera/11 - Bohemian Rhapsody.mp3` |
| `{buchstabe}/{albumartist}/{title}` | `Q/Queen/Bohemian Rhapsody.mp3` |
| `{genre} ({jahrzehnt})/{artist} - {title}` | `Rock (1970er)/Queen - Bohemian Rhapsody.mp3` |

Jeder Teil zwischen zwei `/` ist ein Ordner, die Reihenfolge bestimmst du frei. Ergibt ein Ordnerteil nichts, etwa `{label}` ohne Label, heißt der Ordner „Unbekanntes …“, die Datei wird trotzdem einsortiert.

Zeichen, die Dateisysteme nicht erlauben, werden entfernt. Ist ein Name schon vergeben, kommt ` (2)` dazu. Vorhandene Dateien werden nie überschrieben.

**Beispiele**

Vorschau mit dem Standardmuster:

```bash
music-renamer-cli umbenennen ~/Musik
```

Ausführen:

```bash
music-renamer-cli umbenennen ~/Musik --apply
```

Die ganze Sammlung nach Interpret und Album sortieren, erst als Vorschau:

```bash
music-renamer-cli umbenennen ~/Musik --muster "{artist}/{album}/{track} - {title}"
```

Dasselbe ausführen:

```bash
music-renamer-cli umbenennen ~/Musik --muster "{artist}/{album}/{track} - {title}" --apply
```

Nach Fünf-Jahres-Zeiträumen und darin nach Genre in einen eigenen Ordner sortieren:

```bash
music-renamer-cli umbenennen ~/Musik --muster "{zeitraum}/{genre}/{artist} - {title}" --ziel ~/Musik-sortiert
```

Dasselbe nach Jahrzehnten:

```bash
music-renamer-cli umbenennen ~/Musik --muster "{zeitraum}/{genre}/{artist} - {title}" --zeitraum 10 --ziel ~/Musik-sortiert
```

Ohne Jahr landet eine Datei in „Unbekanntes Jahr“, ohne Genre in „Unbekanntes Genre“.

Fertige Dateien in einen eigenen Ordner verschieben, die Problemfälle bleiben zurück:

```bash
music-renamer-cli umbenennen ~/Musik --muster "{artist}/{album}/{track} - {title}" --ziel ~/Musik-sortiert
```

Dasselbe ausführen:

```bash
music-renamer-cli umbenennen ~/Musik --muster "{artist}/{album}/{track} - {title}" --ziel ~/Musik-sortiert --apply
```

Mit `--ziel` wird verschoben, nicht kopiert. Auf ein anderes Laufwerk dauert das länger, weil jede Datei kopiert werden muss. Vorhandene Dateien im Zielordner werden nie überschrieben, und `undo` holt alles zurück. Das `--ziel` von `dubletten` ist eine eigene Einstellung und davon unabhängig.

Bericht: `umbenennen-vorschau.csv`.

## umwandeln

Wandelt jede Audiodatei nach MP3 um, egal welches Format oder welche Endung. Vorher prüft ffprobe jede Datei außer MP3, Bildern, Texten, Playlisten und Archiven: Hat sie ein bewegtes Bild, ist sie ein Video und bleibt liegen. Hat sie keinen Ton, bleibt sie ebenfalls liegen. Ein eingebettetes Cover zählt nicht als Video. Der Befehl hängt nicht an einer Sammlung.

```bash
music-renamer-cli umwandeln ORDNER oder DATEIEN [--apply] [--ziel ORDNER] [--qualitaet v0|320|256|192] [--originale-behalten]
```

| Option | Wirkung |
|---|---|
| `--apply` | wandelt wirklich um. Ohne sie wird nur geprüft und der Bericht `umwandeln.csv` geschrieben |
| `--qualitaet WERT` | `v0` ist die beste variable Bitrate und Standard, `320`, `256` und `192` sind feste Bitraten |
| `--ziel ORDNER` | legt die MP3s in diesen Ordner, mit denselben Unterordnern wie im angegebenen Ordner. Die Originale bleiben dann, wo sie sind, und am Ziel vorhandene MP3s werden übersprungen |
| `--originale-behalten` | lässt die Originale liegen. Ohne diese Option wandern sie nach `Originale vor dem Umwandeln` im angegebenen Ordner |

Die MP3 entsteht neben dem Original mit gleichem Namen. Tags und Cover werden übernommen, jede MP3 wird nach dem Umwandeln auf ihre Länge geprüft. MP3-Dateien und Dateien, neben denen schon eine gleichnamige MP3 liegt, bleiben unberührt. `undo` holt die Originale zurück und entfernt die MP3.

**Beispiele**

Erst prüfen, was umgewandelt würde:

```bash
music-renamer-cli umwandeln ~/Musik
```

Ausgabe:

```
Geprüft: 312 Dateien. Umwandeln: 298. Videos, die liegen bleiben: 9. Aus anderen Gründen liegen: 5.
```

Umwandeln mit 320 kbit/s, Originale bleiben liegen:

```bash
music-renamer-cli umwandeln ~/Musik --qualitaet 320 --originale-behalten --apply
```

Nur einzelne Dateien:

```bash
music-renamer-cli umwandeln ~/Downloads/live.flac ~/Downloads/interview.m4a --apply
```

Unter Windows und macOS ist ffmpeg im Programm enthalten. Unter Linux installiert `apt` es mit dem Paket mit, sonst `sudo apt install ffmpeg`.

## undo

Nimmt den **letzten** ausgeführten Schritt zurück, ohne Rückfrage. Verschobene Dateien gehen an ihren alten Platz, Tags bekommen ihren alten Wert, eingebettete Cover und Songtexte werden entfernt.

```bash
music-renamer-cli undo
```

Ein weiterer Aufruf nimmt den Schritt davor zurück. Dasselbe Protokoll nutzt auch das Fenster: Was dort unter „Verlauf“ steht, nimmt `undo` genauso zurück, solange derselbe Benutzer arbeitet.

Liegt am alten Platz inzwischen eine andere Datei, wird nichts überschrieben. Das Programm nennt die Datei, und du kannst das Problem lösen und `undo` erneut aufrufen.

## vergessen

Löscht alle gespeicherten Suchergebnisse und Klang-Fingerabdrücke, ohne Rückfrage. Der nächste Lauf sucht alles neu. Deine Musik und die Protokolle für `undo` bleiben unverändert.

```bash
music-renamer-cli vergessen
```

Nützlich, wenn ein Lauf fehlerhaft war. Das kostet Zeit, denn die nächste Suche dauert wieder so lange wie die erste.

## update

Prüft, ob es auf GitHub eine neue Version gibt, und zeigt den Link. Installiert wird dabei nichts.

```bash
music-renamer-cli update
```

Unter Windows bringt das Update der Fenster-Version oder das neue Setup auch die Befehlszeile mit, unter Linux installierst du das neue Paket wie in [Linux](Linux.md#update) beschrieben.

## Key und Token

Die Klangerkennung ist eingebaut und braucht keinen Key. Für Discogs als zweite Quelle liest die Befehlszeile ein Token aus einer Umgebungsvariablen, nicht aus den Einstellungen des Fensters.

| Variable | Wofür | Wo es ihn gibt |
|---|---|---|
| `DISCOGS_TOKEN` | zweite Quelle, wenn MusicBrainz nichts findet | kostenlos unter [Discogs-Einstellungen](https://www.discogs.com/settings/developers) |
| `ACOUSTID_KEY` | nur für Sonderfälle, ersetzt den eingebauten AcoustID-Key | eine eigene Anwendung auf [acoustid.org](https://acoustid.org/new-application) |

Linux und macOS, gilt für das aktuelle Terminal:

```bash
export DISCOGS_TOKEN="dein-token"
```

Windows PowerShell, dauerhaft ab dem nächsten neuen Terminal:

```powershell
setx DISCOGS_TOKEN "dein-token"
```

Fehlt `fpcalc`, meldet das Programm „Hinweis: fpcalc fehlt, die Suche läuft nur über Name und Tags“. Alles andere funktioniert trotzdem.

## Der komplette Ablauf für eine Sammlung

Erstelle vorher eine Sicherung. Das Programm verändert deine Dateien, und `undo` ersetzt keine Sicherung.

1. Dubletten ansehen, Bericht prüfen:

   ```bash
   music-renamer-cli dubletten ~/Musik
   ```

2. Dubletten verschieben:

   ```bash
   music-renamer-cli dubletten ~/Musik --apply
   ```

3. Metadaten mit wenigen Dateien ausprobieren:

   ```bash
   music-renamer-cli tags ~/Musik --limit 50 --cover --songtexte
   ```

4. Metadaten für alles suchen, Bericht prüfen:

   ```bash
   music-renamer-cli tags ~/Musik --cover --songtexte
   ```

5. Metadaten schreiben:

   ```bash
   music-renamer-cli tags ~/Musik --cover --songtexte --apply
   ```

6. Umbenennen ansehen, Bericht prüfen:

   ```bash
   music-renamer-cli umbenennen ~/Musik --muster "{artist}/{album}/{track} - {title}"
   ```

7. Umbenennen ausführen:

   ```bash
   music-renamer-cli umbenennen ~/Musik --muster "{artist}/{album}/{track} - {title}" --apply
   ```

Die Reihenfolge ist wichtig: Erst wenn die Tags stimmen, entstehen gute Dateinamen.

## Lange Läufe

MusicBrainz erlaubt eine Anfrage pro Sekunde, große Sammlungen brauchen also Tage. Das Programm ist dafür gebaut:

- **Fortschritt:** Etwa alle 30 Sekunden steht der Stand mit Restzeit im Terminal.
- **Verbindung weg:** Das Programm meldet „Achtung: keine Verbindung“, pausiert ohne Zeitlimit und läuft von selbst weiter.
- **Abbrechen:** Mit Strg+C beendest du den Lauf. Dabei kann eine technische Fehlermeldung erscheinen, das ist unkritisch. Gefundene Treffer sind gespeichert.
- **Fortsetzen:** Starte denselben Befehl noch einmal. Bekannte Titel werden übersprungen, und das Programm meldet, wie viele es übernommen hat.

Auf einem Server läuft der Befehl am besten in `tmux`, dann überlebt er das Abmelden:

```bash
tmux new -s musik
```

Darin startest du den Befehl. Mit Strg+B und danach D trennst du dich, mit diesem Befehl kommst du zurück:

```bash
tmux attach -t musik
```

Ohne `tmux` geht es mit `nohup`, die Ausgabe steht dann in `lauf.log`:

```bash
nohup music-renamer-cli tags ~/Musik --cover --songtexte > lauf.log 2>&1 &
```

## Dateien und Berichte

| System | Datenordner |
|---|---|
| Linux | `~/.local/share/Music Renamer`, oder `$XDG_DATA_HOME/Music Renamer`, wenn gesetzt |
| Windows | `%LOCALAPPDATA%\Music Renamer` |
| macOS | `~/Library/Application Support/Music Renamer` |

| Datei | Inhalt |
|---|---|
| `berichte/dubletten.csv` | alle Dubletten mit Aktion |
| `berichte/tags-vorschau.csv` | geplante Metadaten mit Quelle und Trefferwert |
| `berichte/nicht-gefunden.csv` | Dateien ohne sicheren Treffer |
| `berichte/genres.csv` | alle Genres mit Anzahl und neuem Genre |
| `berichte/umwandeln.csv` | jede geprüfte Datei mit Format, Länge und Ergebnis der Prüfung |
| `berichte/umbenennen-vorschau.csv` | alte und neue Namen |
| `berichte/defekte-dateien.csv` | Dateien, die sich nicht lesen ließen |
| `data/mp3org.sqlite` | Sammlung und gespeicherte Treffer |
| `data/journal-*.jsonl` | Protokolle für `undo` |
| `genre-regeln.json` | eigene Genre-Zuordnungen |
| `live-protokoll.txt` | was das Fenster gerade tut, Datei für Datei, für das **Live-Fenster** |

Die Berichte sind CSV-Dateien mit Semikolon und lassen sich direkt in Excel oder LibreOffice öffnen. Jeder Lauf überschreibt den Bericht des gleichen Schritts. Lösche den Ordner `data` nicht während oder zwischen Läufen, sonst muss die Suche von vorne beginnen und `undo` geht nicht mehr.

## Unterschiede zum Fenster

| | Fenster | Befehlszeile |
|---|---|---|
| Prüfansicht vor dem Ausführen | ja | nein |
| Zurücknehmen | beliebig weit über „Verlauf“ | Schritt für Schritt mit `undo` |
| Tag-Editor | ja | nein |
| Dateien einzeln per Ziehen umbenennen | ja | nein, `umbenennen` arbeitet immer mit einem ganzen Ordner |
| Sprache | Deutsch oder Englisch | Deutsch |
| Key und Token | gespeichert in den Einstellungen | Umgebungsvariablen |
| Update installieren | im Programm | von Hand, unter Windows zusammen mit dem Fenster |
