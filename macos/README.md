# CratePrep – macOS-App

Macht neue Tracks CDJ-fertig: FLAC ➔ AIFF, ab in Rekordbox, nach Genre und BPM einsortiert.
Grafische Oberfläche für die Rekordbox-Skripte in diesem Ordner.

## Benutzen

1. `CratePrep.app` in den Programme-Ordner ziehen und öffnen.
   Beim ersten Start meldet macOS ggf. „nicht verifizierter Entwickler“: Rechtsklick auf die App ➔ **Öffnen**
   (oder im Terminal: `xattr -dr com.apple.quarantine "/Applications/CratePrep.app"`).
2. **Quellordner** wählen (dort liegen die neuen Songs).
3. Rekordbox schließen (die App zeigt den Status und kann Rekordbox beenden).
4. **Update Tracks** klicken:
   1. FLACs aus dem Quellordner verlustfrei in AIFF umwandeln (Originale ➔ `~/Music/FLAC-Originale`).
      WAV, MP3, M4A und AIFF bleiben, wie sie sind.
   2. Neue Songs in Rekordbox in „Tracks/All“ aufnehmen. Songs, die schon in Rekordbox sind
      (gleicher Pfad oder gleicher Dateiname), werden erkannt und nicht angefasst.
   3. FLACs, die schon in Rekordbox sind, umwandeln, Export-Fehler reparieren
   4. nach Genre und BPM einsortieren (neue Songs zusätzlich in „Neu“)
5. Rekordbox öffnen und die neuen Songs analysieren lassen (Wellenform, Beatgrid, Tonart).

Jede Funktion lässt sich auch einzeln starten. Mit **Probelauf** wird nur angezeigt, was passieren würde.
Vor jeder Änderung wird `master.db` gesichert (`~/Library/Pioneer/rekordbox/master.backup-sort-*.db`).

**Einstellungen** (Werkzeugleiste) öffnet `~/Library/Application Support/CratePrep/genre_config.py`:
Genre-Gruppen, BPM-Bereiche, Set-Namen.

Voraussetzungen: Mac mit Apple Silicon, macOS 14 oder neuer, Rekordbox 6/7.

## Bauen

```
./macos/build_app.sh        # ➔ macos/build/CratePrep.app
swift test --package-path macos
venv/bin/python -m unittest discover -s tests -t .
```

Zum Bauen nötig: Xcode (bzw. Command Line Tools) und `uv` (`brew install uv`).
Die App bringt ihr eigenes Python mit allen Paketen aus `requirements.txt` mit.
