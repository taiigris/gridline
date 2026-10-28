"""Überträgt Hot Cues, Memory Cues und Loops von Beatport-Streams auf die gekauften Songs.

Für jeden Beatport-Stream mit Cues in deiner Sammlung wird der gekaufte Song in "Tracks/All" gesucht:
    - gleicher Titel (Zusätze wie "(Extended Mix)" / "(Original Mix)" werden ignoriert),
      oder der gekaufte Titel beginnt mit dem Stream-Titel ("Sprite" -> "Sprite (Negitiv Extended Remix)")
    - gleiche Länge (max. MAX_LENGTH_DIFF_S Sekunden Unterschied)
    - mindestens ein gemeinsamer Künstler (falls bei beiden eingetragen)
Nur eindeutige Treffer werden übertragen. Vorhandene Cues werden zusammengeführt, nicht überschrieben:
    - leerer Hot-Cue-Slot / fehlender Memory Cue -> Cue wird angelegt (inkl. Loop und Auto-Loop)
    - gleicher Cue an derselben Stelle, aber ohne Loop / Auto-Loop -> Loop wird ergänzt
    - eigener Cue im Slot an anderer Stelle -> bleibt, wird nur gemeldet
Mehrfach ausführen ist ungefährlich: Was schon da ist, wird übersprungen.

Streams starten minimal später als die gekaufte Datei (AAC-Vorlauf, ca. 46 ms).
Der Versatz wird pro Song aus den Beatgrids gemessen und beim Übertragen herausgerechnet.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python copy_cues_from_streams.py --dry-run
    python copy_cues_from_streams.py
"""
import argparse
import re
import statistics
import sys
from datetime import datetime
from uuid import uuid4

from pyrekordbox import MasterDatabase
from pyrekordbox.masterdb import models
from pyrekordbox.utils import get_rekordbox_pid

from genre_config import FOLDER_NAME, PLAYLIST_NAME
from sort_rekordbox_playlist import backup_database, find_folder, load_songs

# ==========================================
# KONFIGURATION
# ==========================================
SAME_POSITION_MS = 100         # vorhandener Cue gilt als "derselbe", wenn er so nah an der Stream-Position liegt
STREAM_FILE_TYPE = 20         # Rekordbox-Dateityp für Streaming-Songs
MAX_LENGTH_DIFF_S = 1          # erlaubter Längenunterschied Stream <-> Kauf
DEFAULT_OFFSET_MS = -46.0      # Versatz, falls keiner gemessen werden kann
MAX_OFFSET_DEVIATION_MS = 20   # gemessene Werte, die so weit vom Median abweichen, gelten als unsicher
FRAMES_PER_SECOND = 150        # Rekordbox speichert Cue-Positionen zusätzlich in 1/150 s

VERSION_SUFFIX = re.compile(
    r"[\(\[]\s*(extended|original|radio|club)?\s*(mix|version|edit)?\s*[\)\]]$|\(320kbps\)$", re.IGNORECASE
)
ARTIST_SPLIT = re.compile(r",|&|/|;|\bfeat\.?|\bft\.?|\bvs\.?", re.IGNORECASE)


# ==========================================
# ZUORDNUNG STREAM -> KAUF
# ==========================================
def normalize_title(title: str | None) -> str:
    """Kleinbuchstaben, ohne Versions-Zusätze am Ende und ohne Sonderzeichen."""
    text = (title or "").strip()
    while True:
        stripped = VERSION_SUFFIX.sub("", text).strip()
        if stripped == text:
            break
        text = stripped
    return " ".join(re.sub(r"[^\w]+", " ", text.lower()).split())


def artist_names(content) -> set[str]:
    name = content.Artist.Name if content.Artist else ""
    return {part.strip().lower() for part in ARTIST_SPLIT.split(name or "") if part.strip()}


def find_purchase(stream, purchases: list[tuple[str, object]]):
    """Gibt (gekaufter Song, None) oder (None, Grund) zurück.

    `purchases` ist eine Liste von (normalisierter Titel, Song).
    """
    key = normalize_title(stream.Title)
    stream_artists = artist_names(stream)

    def plausible(song) -> bool:
        same_length = abs((song.Length or 0) - (stream.Length or 0)) <= MAX_LENGTH_DIFF_S
        song_artists = artist_names(song)
        return same_length and (not stream_artists or not song_artists or bool(song_artists & stream_artists))

    exact = [song for title, song in purchases if title == key and plausible(song)]
    prefixed = [song for title, song in purchases if title.startswith(key + " ") and plausible(song)]
    candidates = exact or prefixed
    if not candidates:
        return None, "kein gekaufter Song mit gleichem Titel, Künstler und gleicher Länge"
    if len(candidates) > 1:
        return None, f"mehrdeutig ({len(candidates)} Treffer)"
    return candidates[0], None


# ==========================================
# VERSATZ
# ==========================================
def first_beat(db: MasterDatabase, content) -> tuple[float, float] | None:
    """(Zeit des ersten Beats in ms, BPM) aus der Rekordbox-Analyse, sonst None."""
    try:
        anlz = db.read_anlz_file(content, "DAT")
        if anlz is None:
            return None
        _, bpms, times = anlz.get("beat_grid")
        return float(times[0]) * 1000, float(bpms[0])
    except Exception:  # fehlende/kaputte Analyse -> Fallback auf Median
        return None


def measure_offset(db: MasterDatabase, stream, purchase) -> float | None:
    """Versatz Kauf - Stream in ms, gemessen am Beatgrid (nur bei gleichem BPM)."""
    stream_beat, purchase_beat = first_beat(db, stream), first_beat(db, purchase)
    if not stream_beat or not purchase_beat or abs(stream_beat[1] - purchase_beat[1]) > 0.05:
        return None
    interval = 60000 / stream_beat[1]
    delta = (purchase_beat[0] - stream_beat[0]) % interval
    return delta - interval if delta > interval / 2 else delta


def choose_offsets(measured: dict[str, float | None]) -> tuple[dict[str, float], float]:
    """Gemessener Versatz pro Song, unplausible/fehlende Werte -> Median aller Messungen."""
    valid = [value for value in measured.values() if value is not None]
    median = statistics.median(valid) if valid else DEFAULT_OFFSET_MS
    chosen = {
        key: value if value is not None and abs(value - median) <= MAX_OFFSET_DEVIATION_MS else median
        for key, value in measured.items()
    }
    return chosen, median


# ==========================================
# CUES KOPIEREN
# ==========================================
def shifted_ms(msec: int | None, offset_ms: float) -> int | None:
    """Verschiebt eine Position; -1/None (kein Loop-Ende) bleibt unverändert."""
    if msec is None or msec < 0:
        return msec
    return max(0, round(msec + offset_ms))


def to_frame(msec: int | None) -> int:
    return 0 if msec is None or msec < 0 else round(msec * FRAMES_PER_SECOND / 1000)


def new_cue(db: MasterDatabase, cue, purchase, offset_ms: float, now: datetime):
    """Neuer, verschobener Cue für den gekauften Song (Kopie von `cue`)."""
    in_ms, out_ms = shifted_ms(cue.InMsec, offset_ms), shifted_ms(cue.OutMsec, offset_ms)
    return models.DjmdCue.create(
        ID=str(db.generate_unused_id(models.DjmdCue, is_28_bit=False)),
        ContentID=str(purchase.ID),
        ContentUUID=purchase.UUID,
        UUID=str(uuid4()),
        InMsec=in_ms, InFrame=to_frame(in_ms), InMpegFrame=0, InMpegAbs=0,
        OutMsec=out_ms, OutFrame=to_frame(out_ms), OutMpegFrame=0, OutMpegAbs=0,
        Kind=cue.Kind, Color=cue.Color, ColorTableIndex=cue.ColorTableIndex,
        ActiveLoop=cue.ActiveLoop, Comment=cue.Comment, BeatLoopSize=cue.BeatLoopSize,
        CueMicrosec=cue.CueMicrosec,
        created_at=now, updated_at=now,
    )


def copy_cues(db: MasterDatabase, source, target, offset_ms: float) -> int:
    """Legt für jeden Cue von `source` einen verschobenen Cue bei `target` an."""
    now = datetime.now()
    cues = db.get_cue(ContentID=source.ID).all()
    for cue in cues:
        db.add(new_cue(db, cue, target, offset_ms, now))
    return len(cues)


# ==========================================
# ZUSAMMENFÜHREN MIT VORHANDENEN CUES
# ==========================================
def has_loop(cue) -> bool:
    return (cue.OutMsec or 0) > 0


HOT_CUE_LETTERS = {1: "A", 2: "B", 3: "C", 5: "D", 6: "E", 7: "F", 8: "G", 9: "H"}  # Rekordbox überspringt 4


def slot_name(cue) -> str:
    return f"Hot Cue {HOT_CUE_LETTERS.get(cue.Kind, cue.Kind)}" if cue.Kind else "Memory Cue"


def find_counterpart(cue, targets: list, in_ms: int):
    """Entsprechender Cue im gekauften Song: gleicher Hot-Cue-Slot bzw. Memory Cue an derselben Stelle."""
    if cue.Kind:
        return next((t for t in targets if t.Kind == cue.Kind), None)
    return next((t for t in targets if t.Kind == 0 and abs(t.InMsec - in_ms) <= SAME_POSITION_MS), None)


def missing_loop(source, target) -> bool:
    """True, wenn der Stream-Cue einen Loop / Auto-Loop hat, der beim gekauften Song fehlt."""
    return (has_loop(source) and not has_loop(target)) or (bool(source.ActiveLoop) and not target.ActiveLoop)


def plan_merge(db: MasterDatabase, stream, purchase, offset_ms: float) -> tuple[list, list, list[str]]:
    """([fehlende Stream-Cues], [(Stream-Cue, Ziel-Cue) ohne Loop], [eigene Cues, die bleiben])."""
    targets = db.get_cue(ContentID=purchase.ID).all()
    missing, loops, kept = [], [], []
    for cue in sorted(db.get_cue(ContentID=stream.ID).all(), key=lambda c: (c.Kind, c.InMsec)):
        in_ms = shifted_ms(cue.InMsec, offset_ms)
        target = find_counterpart(cue, targets, in_ms)
        if target is None:
            missing.append(cue)
        elif abs(target.InMsec - in_ms) > SAME_POSITION_MS:
            kept.append(f"{slot_name(cue)}: dein eigener Cue liegt woanders – nicht überschrieben")
        elif missing_loop(cue, target):
            loops.append((cue, target))
    return missing, loops, kept


def apply_loop(source, target, offset_ms: float, now: datetime) -> None:
    """Übernimmt Loop-Ende, Auto-Loop und Loop-Länge des Stream-Cues in den vorhandenen Cue."""
    out_ms = shifted_ms(source.OutMsec, offset_ms)
    target.OutMsec, target.OutFrame = out_ms, to_frame(out_ms)
    target.ActiveLoop, target.BeatLoopSize = source.ActiveLoop, source.BeatLoopSize
    target.updated_at = now


# ==========================================
# ABLAUF
# ==========================================
def load_streams(db: MasterDatabase) -> list:
    """Alle Beatport-Streams mit Cues aus der Sammlung – auch die, die schon aus den Sets ersetzt wurden."""
    return [s for s in db.get_content(FileType=STREAM_FILE_TYPE).all() if db.get_cue(ContentID=s.ID).count() > 0]


def plan_transfers(streams: list, purchases: list) -> list[tuple]:
    """Ordnet Streams zu und gibt [(stream, kauf)] zurück (je gekauftem Song höchstens ein Stream)."""
    titled = [(normalize_title(s.Title), s) for s in purchases if s.FileType != STREAM_FILE_TYPE]

    pairs, used_targets = [], set()
    for stream in sorted(streams, key=lambda s: s.Title or ""):
        purchase, _ = find_purchase(stream, titled)
        if purchase is None:
            continue  # Stream nicht gekauft – nichts zu tun
        if purchase.ID in used_targets:
            print(f"[–] {stream.Title}: gekaufter Song bekommt schon Cues von einem anderen Stream")
            continue
        used_targets.add(purchase.ID)
        pairs.append((stream, purchase))
    return pairs


def merge_pair(db: MasterDatabase, stream, purchase, offset_ms: float, dry_run: bool) -> tuple[int, int]:
    """Ergänzt fehlende Cues und Loops eines Paares. Gibt (neue Cues, ergänzte Loops) zurück."""
    missing, loops, kept = plan_merge(db, stream, purchase, offset_ms)
    if not (missing or loops):
        return 0, 0
    parts = [f"{len(missing)} Cues neu" if missing else "", f"{len(loops)} Loops ergänzt" if loops else ""]
    print(f"[{'~' if dry_run else '✓'}] {stream.Title} ➔ {purchase.Title} ({offset_ms:+.0f} ms): "
          f"{', '.join(p for p in parts if p)}")
    for line in kept:
        print(f"      [–] {line}")
    if not dry_run:
        now = datetime.now()
        for cue in missing:
            db.add(new_cue(db, cue, purchase, offset_ms, now))
        for source, target in loops:
            apply_loop(source, target, offset_ms, now)
    return len(missing), len(loops)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cues von Beatport-Streams auf gekaufte Songs übertragen.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        streams = load_streams(db)
        purchases = load_songs(db, find_folder(db, FOLDER_NAME), PLAYLIST_NAME)
        print(f"{len(streams)} Beatport-Streams mit Cues gefunden.\n")

        pairs = plan_transfers(streams, purchases)
        offsets, median = choose_offsets({s.ID: measure_offset(db, s, p) for s, p in pairs})
        print(f"{len(pairs)} davon gekauft. Versatz Stream -> Kauf: Median {median:+.0f} ms\n")

        if not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")
        results = [merge_pair(db, s, p, offsets[s.ID], args.dry_run) for s, p in pairs]
        added, looped = sum(r[0] for r in results), sum(r[1] for r in results)
        songs = sum(1 for r in results if any(r))

        if args.dry_run:
            print(f"\nProbelauf – würde bei {songs} Songs {added} Cues anlegen und {looped} Loops ergänzen. "
                  "Nichts wurde geändert.")
            return
        db.commit()
        print(f"\nFertig! Bei {songs} Songs {added} Cues angelegt und {looped} Loops ergänzt.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
