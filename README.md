<p align="center">
  <img src="docs/images/logo.png" alt="Gridline-Logo" width="128" height="128">
</p>

<h1 align="center">Gridline</h1>

<p align="center">
  <strong>Macht neue Tracks CDJ-fertig – mit einem Klick.</strong><br>
  FLAC ➔ AIFF, ab in Rekordbox, nach Genre und BPM einsortiert, Analyse geprüft und mit Hot Cues inkl. Last Drop.
</p>

<p align="center">
  <img alt="macOS 14+" src="https://img.shields.io/badge/macOS-14%2B-black?logo=apple">
  <img alt="Apple Silicon" src="https://img.shields.io/badge/Apple%20Silicon-arm64-black">
  <img alt="Rekordbox 6/7" src="https://img.shields.io/badge/Rekordbox-6%20%2F%207-black">
  <img alt="Python 3.14" src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white">
  <img alt="SwiftUI" src="https://img.shields.io/badge/SwiftUI-F05138?logo=swift&logoColor=white">
</p>

<p align="center">
  <img src="docs/images/screenshot.png" alt="Gridline – Hauptfenster" width="820">
</p>

---

## Was Gridline macht

Neue Songs aus Beatport, Bandcamp oder SoundCloud landen meist als FLAC in einem Download-Ordner.
CDJs spielen kein FLAC, Rekordbox will die Songs sortiert haben und für jeden Song braucht es
Beatgrid und Cues. Gridline erledigt den Weg dahin:

| | Funktion | Was passiert |
|---|---|---|
| 🔄 | **Update Tracks** | Alles in einem Durchgang: importieren, umwandeln, reparieren, Export prüfen, sortieren, Analyse prüfen, Hot Cues setzen |
| ⬇️ | **Songs importieren** | Neue Songs aus dem Quellordner in `Tracks/All` aufnehmen – Titel, Künstler, Genre, BPM und Label aus den Tags. Vorhandene Songs werden erkannt |
| 🌊 | **FLAC ➔ AIFF** | Verlustfrei umwandeln, Cues und Loops bleiben erhalten. Originale ➔ `~/Music/FLAC-Originale` |
| 🔧 | **Export-Fehler reparieren** | Getarnte AAC-Dateien (`.mp3`) und fehlende Dateien in Sets reparieren |
| 🎵 | **Nach Standardprofil sortieren** | Gridline-Profil: Genre-Ordner mit BPM-Listen – oder dein eigenes Profil (siehe *Sets & Profile*). Neue Songs zusätzlich in `Neu` |
| 🔍 | **Analyse prüfen** | Neue *und* bereits einsortierte Songs ohne Rekordbox-Analyse in `Tracks/Nicht analysiert` sammeln |
| 🚩 | **Hot Cues automatisch setzen** | Intro, Drop, Break, Last Drop und Outro aus der Phrasenanalyse – läuft auch in *Update Tracks* |
| 🔁 | **Hot-Cue-Loops ➔ Memory-Loops** | Loops auf Hot Cues werden zu Memory-Loops mit *Active Loop* – der CDJ läuft beim Abspielen von selbst in den Loop |
| 📁 | **Sets nach `Tracks/Sets`** | Set-Wiedergabelisten an einem Ort sammeln |
| 🔖 | **Cues von Streams übernehmen** | Hot Cues, Memory Cues und Loops von Beatport-Streams auf gekaufte Songs übertragen |
| ⇄ | **Streams in Sets ersetzen** | Beatport-Streams in Sets gegen die gekauften Dateien tauschen (für den USB-Export) |
| 🛡️ | **Export prüfen (XDJ-RX3)** | Prüft vor dem USB-Export, ob alle Songs in `Tracks` auf dem XDJ-RX3 laufen. 32-Bit- und Hi-Res-Dateien ➔ 24-Bit-AIFF, fehlende oder kaputte Dateien werden gemeldet – läuft auch in *Update Tracks* |

Ergebnis in Rekordbox:

```
Tracks/
├── All                    alle Songs
├── Neu                    seit dem letzten Leeren neu einsortiert
├── Nicht analysiert       hier alles markieren ➔ „Titel analysieren“
├── Afro House/
│   ├── Alle
│   ├── 120-123 BPM
│   └── 124-126 BPM …
├── Tech House/ …
├── Trance                 kleines Genre: eine einzige Liste
└── Sets/
```

## Sets & Profile

Im Tab **Sets & Profile** legst du fest, *wie* Gridline deine Songs einsortiert.

<p align="center">
  <img src="docs/images/profile.png" alt="Gridline – Sets & Profile mit dem Gridline-Profil" width="820">
</p>

- **Gridline-Profil** (eingebaut): die bekannte Genre-/BPM-Struktur. Lässt sich ansehen, aber nicht ändern –
  mit *Duplizieren & anpassen* wird daraus ein eigenes Profil.
- **Eigene Profile**: Ordner und Listen mit eigenen Namen und Regeln – Genre (Rekordbox- oder Hauptgenre),
  BPM von/bis, Energie 1–10, Tonart (Camelot), Mindestbewertung, Jahr, MyTags. Alle Regeln einer Liste müssen gelten;
  Listen in einem Ordner erben dessen Regeln. Neben jeder Liste steht live, wie viele Songs passen.
- **Standard** (★): *Update Tracks* und *Nach Standardprofil sortieren* verwenden dieses Profil.
- Ein eigenes Profil landet in `Tracks/<Profilname>/`, Songs ohne passende Regel in `Nicht zugeordnet`.
  Die Genre-Ordner bleiben dabei unverändert. Umbenennen in der App benennt in Rekordbox um; entfernte
  Ordner bleiben in Rekordbox stehen und werden nur gemeldet.
- Gespeichert in `~/Library/Application Support/Gridline/profiles.json`.
- Vorlage **Phasen**: Ordner *Opening*, *Warm-up*, *Peak Time* und *Closing* nach Energie – zum Anpassen
  oder um Songs selbst in Phasen-Ordner zu packen.

### Set-Builder

<p align="center">
  <img src="docs/images/set-builder.png" alt="Gridline – Set-Builder mit Energiekurve" width="820">
</p>

Wähle eine Kurve – **Opening** (ruhig ➔ aufbauend), **Peak Time** (hoch, mit Wellen), **Closing**
(ausklingend) oder **Ganzer Abend** – dazu Länge und optional Filter (z. B. nur Afro House, 120–126 BPM).
Gridline schlägt Songs vor, die der Energiekurve folgen, mit harmonischen Übergängen im Camelot-Rad und
sanften Tempo-Wechseln. Danach anpassen:

- 🔒 **Sperren** – der Song bleibt beim *Neu vorschlagen* an seinem Platz
- **Ersetzen** durch einen der vorgeschlagenen Alternativen, **Entfernen**, **Umsortieren** per Ziehen
- **Energie korrigieren** – gilt dann überall in Gridline
- **In Rekordbox speichern** ➔ `Tracks/Sets/<Name>` in genau dieser Reihenfolge (mit Backup, Probelauf möglich)

**Woher die Energie kommt** (1 = ruhig, 10 = Peak): deine manuelle Korrektur, sonst ein Mixed-In-Key-Wert
im Kommentar (`… Energy 7`), sonst berechnet aus der Rekordbox-Analyse – 3-Band-Wellenform (Lautheit und wie
viel des Songs voll aufdreht), Phrasen-Stimmung und BPM, eingeordnet innerhalb deiner Bibliothek. Nichts
verlässt deinen Rechner. Im Set-Builder wird die Energie zusätzlich auf die Songs verteilt, die zum Filter
passen – so hat auch ein reines Afro-House-Set eine echte Kurve. Die erste Berechnung dauert etwa eine halbe
Minute, danach geht es in Sekunden.

## Sicherheit zuerst

Gridline schreibt direkt in die Rekordbox-Bibliothek. Deshalb gilt:

- **Backup vor jeder Änderung** – `master.db` wird mit Zeitstempel gesichert
  (`~/Library/Pioneer/rekordbox/master.backup-sort-*.db`).
- **Probelauf** – mit dem Schalter *Probelauf* wird nur angezeigt, was passieren würde. Das geht auch,
  während Rekordbox läuft.
- **Schreiben nur bei geschlossenem Rekordbox** – die App zeigt den Status an und kann Rekordbox beenden.
- **Eigene Listen bleiben unberührt** – Ordner und Wiedergabelisten mit anderen Namen werden nie
  verändert oder gelöscht.
- **Mehrfach ausführen ist ungefährlich** – was schon erledigt ist, wird übersprungen.

## Hot Cues automatisch setzen

Läuft als **letzter Schritt von „Update Tracks“** – für die Songs in `Tracks/Neu`, inklusive Last Drop.
Einzeln gestartet fragt die Funktion vor dem Schreiben noch einmal nach und kann auch die ganze
Bibliothek bearbeiten.

| Cue | Position (aus der Rekordbox-Phrasenanalyse) |
|---|---|
| **Intro** | Beginn der ersten Phrase |
| **Drop** | Beginn des ersten Drops (Chorus) |
| **Break** | erster Breakdown nach dem Drop, sonst der letzte davor |
| **Last Drop** | Beginn des letzten Drops – nur wenn es mehr als einen gibt |
| **Outro** | Beginn des Outros |

- **Welche Songs:** in *Update Tracks* immer nur die Songs in `Tracks/Neu`. Einzeln gestartet kommt mit
  *„Hot Cues auch für bestehende Songs setzen“* die ganze Bibliothek dazu.
- **Nur analysierte Songs:** Frisch importierte Songs sind noch nicht analysiert und werden beim ersten
  Durchlauf übersprungen. Nach dem Analysieren *Update Tracks* einfach erneut ausführen.
- **Was nie verändert wird:** Songs mit **irgendeiner** Markierung – Hot Cue, Memory Cue oder Loop,
  ob in der Datenbank oder in den Analysedateien.
- **Last Drop nachrüsten:** In *Update Tracks* immer aktiv, einzeln über *„‚Last Drop‘ bei automatisch
  gesetzten Cues ergänzen“*: Songs,
  deren Cues **alle** noch unverändert von Gridline stammen, den fehlenden Last Drop dazu.
  Vorhandene Cues werden dabei nicht angefasst.
- **Voraussetzung:** In Rekordbox *Einstellungen ➔ Analyse ➔ Phrase* aktivieren und die Songs analysieren.

> [!TIP]
> Die Qualität hängt von der Phrasenerkennung in Rekordbox ab. Am besten zuerst einen Probelauf machen
> und mit den Songs in `Neu` testen.

## Hot-Cue-Loops ➔ Memory-Loops

Auf CDJs und XDJs startet ein Loop beim Durchspielen nur dann von selbst, wenn er ein **Memory-Loop mit
„Active Loop“** ist. Liegt der Loop auf einem Hot Cue, läuft der Song einfach weiter – auch wenn der Hot Cue
in Rekordbox als „Active Loop“ markiert ist.

- **Was passiert:** Jeder Hot Cue mit Loop wird zu einem Memory-Loop – gleiche Position, Länge, Name und
  Farbe. Der Hot-Cue-Slot wird frei. Hot Cues ohne Loop und vorhandene Memory Cues bleiben unverändert.
- **Ein Active Loop pro Song** (mehr erlaubt Rekordbox nicht): ein schon aktiver Memory-Loop bleibt aktiv,
  sonst der Loop, den du in Rekordbox als „Active Loop“ markiert hattest, sonst der früheste.
- **Keine Doppelten:** Gibt es denselben Loop schon als Memory-Loop, entfällt nur der Hot Cue.
- **Songs ausnehmen:** Beim Klick zeigt die App alle betroffenen Songs mit ihren Loops. Ohne Häkchen bleibt ein
  Song komplett unverändert. Die Auswahl wird gemerkt und ist beim nächsten Mal schon abgewählt.
  Auf der Kommandozeile: `--auslassen SONG_ID …`.
- Betrifft sonst die ganze Sammlung. Vorher wird ein Backup angelegt. Mehrfach ausführen ist ungefährlich.

## Export prüfen (XDJ-RX3)

Rekordbox exportiert auch Dateien, die der XDJ-RX3 nicht abspielen kann – auf dem Gerät gibt es dann nur eine
Fehlermeldung. Typisch sind **WAVs mit 32 Bit (Float)**: Der RX3 kann WAV/AIFF nur mit 16 oder 24 Bit und
44,1 bzw. 48 kHz.

| Problem | Was passiert |
|---|---|
| 32 Bit oder andere Samplerate (WAV, AIFF, FLAC) | Umwandlung in AIFF mit 24 Bit (Samplerate bleibt, sonst 48 kHz). Der Rekordbox-Eintrag zeigt danach auf die AIFF – Cues, Analyse und Wiedergabelisten bleiben. Das Original landet in `~/Music/FLAC-Originale` |
| Datei fehlt, nicht lesbar, größer als 4 GB (FAT32) | wird mit `[!]` gemeldet, lässt sich nicht automatisch beheben |

Läuft als Schritt von **Update Tracks** und einzeln über **Export prüfen (XDJ-RX3)** – im *Probelauf* wird nur
geprüft. Danach in Rekordbox wie gewohnt auf den Stick exportieren.

## Installation

1. `Gridline.app` in den Programme-Ordner ziehen und öffnen.
2. Beim ersten Start meldet macOS ggf. „nicht verifizierter Entwickler“: Rechtsklick auf die App ➔
   **Öffnen** – oder im Terminal:
   ```sh
   xattr -dr com.apple.quarantine "/Applications/Gridline.app"
   ```

**Umstieg von CratePrep:** Gridline hieß früher CratePrep. Beim ersten Start übernimmt Gridline deine
Einstellungen aus `~/Library/Application Support/CratePrep`, den Quellordner und die abgewählten Songs
der Hot-Cue-Loops. Es wird nur kopiert – `CratePrep.app` kann danach gelöscht werden.

Die App bringt ihr eigenes Python samt aller Pakete mit. Homebrew, ffmpeg oder ein venv sind nicht nötig.

**Voraussetzungen:** Mac mit Apple Silicon, macOS 14 oder neuer, Rekordbox 6 oder 7.

## Benutzung

1. **Quellordner** wählen – dort liegen die neuen Songs.
2. Rekordbox schließen.
3. **Update Tracks** klicken.
4. In Rekordbox `Tracks/Nicht analysiert` öffnen, alles markieren (<kbd>⌘</kbd> <kbd>A</kbd>) ➔
   Rechtsklick ➔ **Titel analysieren**.
5. Rekordbox schließen und **Update Tracks** erneut ausführen: Songs mit korrigierten BPM wandern in
   die richtigen BPM-Listen, und die jetzt analysierten Songs bekommen ihre Hot Cues inkl. Last Drop.

Jede Funktion lässt sich auch einzeln starten.

### Einstellungen

**Einstellungen** in der Werkzeugleiste öffnet
`~/Library/Application Support/Gridline/genre_config.py`. Dort stehen:

- Genre-Gruppen (welche Rekordbox-Genres zu welchem Hauptgenre gehören)
- BPM-Bereiche und Mindestgrößen für BPM-Listen
- Namen deiner Set-Wiedergabelisten
- feste Zuordnungen Stream ➔ eigene Datei

## Kommandozeile

Alle Funktionen sind eigenständige Python-Skripte und laufen auch ohne App:

```sh
python -m venv venv && venv/bin/pip install -r requirements.txt

venv/bin/python update_tracks.py --quelle ~/Downloads/Beatport --dry-run
venv/bin/python update_tracks.py --quelle ~/Downloads/Beatport
venv/bin/python check_analysis.py
venv/bin/python check_export.py --dry-run               # nur prüfen
venv/bin/python auto_hot_cues.py --dry-run                 # nur "Neu"
venv/bin/python auto_hot_cues.py --bestehende --dry-run    # ganze Bibliothek
venv/bin/python hot_cue_loops_to_memory.py --dry-run       # Hot-Cue-Loops ➔ Memory-Loops
```

Jedes Skript erklärt seine Optionen mit `--help`.

| Skript | Aufgabe |
|---|---|
| `update_tracks.py` | führt die Schritte von *Update Tracks* nacheinander aus |
| `import_tracks.py` | neue Songs importieren |
| `convert_flac_to_aiff.py` | FLACs in der Bibliothek umwandeln |
| `fix_export_files.py` | Export-Fehler reparieren |
| `sort_rekordbox_playlist.py` | nach Genre und BPM sortieren |
| `check_analysis.py` | nicht analysierte Songs sammeln |
| `check_export.py` | Export-Tauglichkeit für den XDJ-RX3 prüfen und beheben |
| `auto_hot_cues.py` | automatische Hot Cues (auch Teil von `update_tracks.py`) |
| `hot_cue_loops_to_memory.py` | Hot-Cue-Loops in Memory-Loops mit Active Loop umwandeln |
| `move_sets_to_tracks.py` | Sets verschieben |
| `copy_cues_from_streams.py` | Cues von Streams übertragen |
| `replace_streams_in_sets.py` | Streams in Sets ersetzen |
| `fix_genres.py` | Genres anhand einer eigenen Liste korrigieren |
| `genre_config.py` | Einstellungen |
| `audio_convert.py` | Hilfsmodul für die Umwandlung |

## Entwicklung

```sh
./macos/build_app.sh                               # ➔ macos/build/Gridline.app
swift test --package-path macos                    # Tests der App
venv/bin/python -m unittest discover -s tests -t . # Tests der Skripte
```

Zum Bauen nötig: Xcode bzw. die Command Line Tools und [`uv`](https://github.com/astral-sh/uv)
(`brew install uv`). Das Build-Skript bettet Python 3.14 mit allen Paketen aus `requirements.txt` ein
und signiert die App ad hoc.

```
.
├── *.py                 Rekordbox-Skripte (eigenständig lauffähig)
├── tests/               Python-Tests
├── docs/images/         Logo und Screenshots
└── macos/
    ├── Sources/         SwiftUI-App (startet die Skripte, zeigt das Protokoll)
    ├── Tests/           Swift-Tests
    ├── Resources/       App-Icon (AppIcon-1024.png ➔ make_icns.sh ➔ AppIcon.icns)
    └── build_app.sh     baut Gridline.app
```

Die Rekordbox-Datenbank wird über [pyrekordbox](https://github.com/dylanljones/pyrekordbox) gelesen und
geschrieben, die Tags über [mutagen](https://github.com/quodlibet/mutagen).

## Hinweis

Gridline ist ein privates Projekt und steht in keiner Verbindung zu AlphaTheta oder Pioneer DJ.
„rekordbox“ ist eine Marke der AlphaTheta Corporation. Benutzung auf eigene Gefahr – Backups werden
automatisch angelegt, ein eigenes Backup deiner Bibliothek schadet trotzdem nie.
