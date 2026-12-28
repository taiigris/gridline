"""Zentrales Skript: neue Songs holen, umwandeln, reparieren und nach Genre/BPM einsortieren.

Führt nacheinander aus (Beatport-Stream-Tools sind bewusst nicht dabei):
    1. import_tracks.py            – neue Songs aus dem Quellordner (--quelle) aufnehmen (FLAC ➔ AIFF),
                                     vorhandene erkennen (entfällt ohne --quelle)
    2. convert_flac_to_aiff.py     – FLACs, die schon in Rekordbox sind, in AIFF umwandeln
    3. fix_export_files.py         – getarnte AAC-Dateien (.mp3) und fehlende Dateien reparieren
    4. check_export.py             – prüfen, ob alle Songs in "Tracks" auf dem XDJ-RX3 laufen; 32-Bit-
                                     bzw. Hi-Res-Dateien in 24-Bit-AIFF umwandeln, Rest melden
    5. sort_by_profile.py          – nach dem Standardprofil einsortieren (Gridline: Genre/BPM),
                                     neue Songs zusätzlich in "Neu"
    6. check_analysis.py           – neue und einsortierte Songs ohne Rekordbox-Analyse
                                     in "Tracks/Nicht analysiert" sammeln
    7. fix_beatgrid.py             – Beatgrid der Songs in "Neu" prüfen und bei klarem Versatz auf die
                                     Kicks schieben (vor den Hot Cues, die auf dem Grid liegen)
    8. auto_hot_cues.py            – Hot Cues (Intro, Drop, Break, Last Drop, Outro) für die Songs in
                                     "Neu" setzen; Songs mit unveränderten Gridline-Cues bekommen den
                                     fehlenden Last Drop. Songs mit eigenen Markierungen bleiben unberührt.

Bricht ab, sobald ein Schritt fehlschlägt. Jeder Schritt legt vorher selbst ein Backup an.
Rekordbox muss zum Schreiben geschlossen sein.

Beispiele:
    python update_tracks.py --quelle ~/Downloads/Beatport --dry-run
    python update_tracks.py --quelle ~/Downloads/Beatport
    python update_tracks.py                   # ohne neue Songs: nur umwandeln, reparieren, sortieren
    python update_tracks.py --neu-leeren      # "Neu" vorher leeren
"""
import argparse
import subprocess
import sys
from pathlib import Path

from pyrekordbox.utils import get_rekordbox_pid

SCRIPT_DIR = Path(__file__).resolve().parent


def build_steps(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """[(Beschreibung, Kommando)] für alle Schritte, mit durchgereichten Optionen."""
    common = ["--dry-run"] if args.dry_run else []
    sort_options = common + (["--neu-leeren"] if args.neu_leeren else [])
    import_step = [("Neue Songs umwandeln und in 'All' aufnehmen",
                    ["import_tracks.py", "--quelle", str(args.quelle), *common])] if args.quelle else []
    return [
        *import_step,
        ("FLACs in der Bibliothek in AIFF umwandeln", ["convert_flac_to_aiff.py", *common]),
        ("Dateien reparieren", ["fix_export_files.py", *common]),
        ("Export für den XDJ-RX3 prüfen und beheben", ["check_export.py", *common]),
        ("Nach Standardprofil sortieren", ["sort_by_profile.py", *sort_options]),
        ("Analyse prüfen", ["check_analysis.py", *common]),
        ("Beatgrid prüfen und ausrichten", ["fix_beatgrid.py", *common]),
        ("Hot Cues setzen (inkl. Last Drop)", ["auto_hot_cues.py", *common, "--last-drop-ergaenzen"]),
    ]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Neue Tracks in Rekordbox reparieren und einsortieren.")
    parser.add_argument("--quelle", type=Path, help="Ordner mit neuen Songs (umwandeln und in 'All' aufnehmen)")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    parser.add_argument("--neu-leeren", action="store_true", help="'Neu' vor dem Einsortieren leeren")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen (Cmd+Q) und erneut starten.")

    steps = build_steps(args)
    for number, (title, command) in enumerate(steps, start=1):
        print(f"\n{'=' * 60}\n{number}/{len(steps)}  {title}\n{'=' * 60}", flush=True)
        result = subprocess.run([sys.executable, *command], cwd=SCRIPT_DIR)
        if result.returncode != 0:
            sys.exit(f"\nAbbruch: Schritt '{title}' ist fehlgeschlagen (Code {result.returncode}). "
                     "Die folgenden Schritte wurden nicht ausgeführt.")

    print(f"\n{'Probelauf fertig – nichts wurde geändert.' if args.dry_run else 'Alles erledigt!'}")


if __name__ == "__main__":
    main()
