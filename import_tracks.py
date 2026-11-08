"""Holt neue Songs aus einem Quellordner nach Rekordbox in die Wiedergabeliste "Tracks/All".

Für jede Audiodatei im Quellordner (inkl. Unterordnern):
    1. FLAC wird verlustfrei in AIFF umgewandelt (audio_convert.py), damit sie auch auf alten
       CDJs läuft. Das Original wandert nach BACKUP_DIR (wird nicht gelöscht).
       WAV, MP3, M4A und AIFF bleiben, wie sie sind.
    2. Der Song wird mit Titel, Künstler, Album, Genre, BPM und Label aus den Tags in Rekordbox
       angelegt und an "Tracks/All" angehängt. Fehlen Ordner oder Liste, werden sie angelegt.

Songs, die schon in Rekordbox sind, werden erkannt und nicht angefasst:
    - gleicher Pfad (auch die schon umgewandelte .aiff einer FLAC), oder
    - gleicher Dateiname ohne Endung an anderer Stelle ("Song.flac" ist da als "Song.aiff").
Ausnahme: Ist der Song am selben Pfad schon in der Rekordbox-Sammlung, aber nicht in "Tracks/All"
(z. B. direkt in Rekordbox gezogen), wird er nur an "Tracks/All" angehängt.
Liegt neben einer schon importierten .aiff noch die FLAC (z. B. nach einem Abbruch), wandert
die FLAC nach BACKUP_DIR.

Danach in Rekordbox die neuen Songs analysieren lassen (Wellenform, Beatgrid, Tonart).
Einsortieren nach Genre/BPM macht sort_rekordbox_playlist.py.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python import_tracks.py --quelle ~/Downloads/Beatport --dry-run
    python import_tracks.py --quelle ~/Downloads/Beatport
"""
import argparse
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from audio_convert import BACKUP_DIR, CONVERTIBLE_SUFFIXES, TrackTags, move_to_backup, read_tags, to_aiff
from genre_config import FOLDER_NAME, PLAYLIST_NAME
from sort_rekordbox_playlist import backup_database, find_child

AUDIO_SUFFIXES = CONVERTIBLE_SUFFIXES | {".wav", ".aiff", ".aif", ".mp3", ".m4a"}
NO_COLOR = "0"

# Ergebnis pro Datei
ADDED, LINKED, KNOWN_PATH, KNOWN_NAME, FAILED = (
    "neu", "aus der Sammlung in All", "schon da", "schon da (anderer Ordner)", "Fehler")


# ==========================================
# DATEIEN
# ==========================================
def find_audio_files(source: Path) -> list[Path]:
    """Alle Audiodateien im Quellordner, sortiert, ohne BACKUP_DIR und macOS-Hilfsdateien ("._")."""
    return sorted(
        path for path in source.rglob("*")
        if path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES
        and not path.name.startswith("._") and not path.is_relative_to(BACKUP_DIR)
    )


def target_path(path: Path) -> Path:
    """Pfad, unter dem der Song in Rekordbox landet (FLAC -> .aiff)."""
    return path.with_suffix(".aiff") if path.suffix.lower() in CONVERTIBLE_SUFFIXES else path


def path_key(path: Path | str) -> str:
    """Vergleichbarer Pfad: macOS liefert Umlaute zerlegt (NFD), Rekordbox speichert sie fertig (NFC)."""
    return unicodedata.normalize("NFC", Path(path).as_posix())


def stem_key(path: Path | str) -> str:
    """Vergleichbarer Dateiname ohne Endung, ohne Groß-/Kleinschreibung."""
    return unicodedata.normalize("NFC", Path(path).stem).casefold()


@dataclass
class Library:
    """Was schon in Rekordbox ist: Pfade und Dateinamen ohne Endung (siehe path_key/stem_key).

    ids: Pfad -> Rekordbox-ID, listed: Pfade, die schon in 'All' stehen.
    """
    paths: set[str]
    stems: set[str]
    ids: dict[str, str] = field(default_factory=dict)
    listed: set[str] = field(default_factory=set)

    @classmethod
    def from_db(cls, db: MasterDatabase, playlist) -> "Library":
        contents = [c for c in db.get_content().all() if c.FolderPath]
        ids = {path_key(c.FolderPath): str(c.ID) for c in contents}
        songs = db.get_playlist_songs(PlaylistID=playlist.ID).all() if playlist is not None else []
        return cls(paths=set(ids),
                   stems={stem_key(c.FileNameL) for c in contents if c.FileNameL},
                   ids=ids,
                   listed={path_key(s.Content.FolderPath) for s in songs if s.Content and s.Content.FolderPath})

    def status(self, path: Path) -> str | None:
        """KNOWN_PATH / KNOWN_NAME, wenn der Song schon in Rekordbox ist, sonst None."""
        if {path_key(path), path_key(target_path(path))} & self.paths:
            return KNOWN_PATH
        if stem_key(path) in self.stems:
            return KNOWN_NAME
        return None

    def is_leftover_original(self, path: Path) -> bool:
        """FLAC, deren AIFF schon in Rekordbox ist, während die FLAC selbst es nicht ist."""
        target = target_path(path)
        return (target != path and target.is_file() and path_key(target) in self.paths
                and path_key(path) not in self.paths)

    def unlisted_content_id(self, path: Path) -> str | None:
        """Rekordbox-ID, wenn der Song am selben Pfad in der Sammlung ist, aber nicht in 'All'.

        Passiert, wenn ein Song direkt in Rekordbox gezogen wurde statt über diesen Import.
        """
        for key in (path_key(target_path(path)), path_key(path)):
            if key in self.ids:
                return None if key in self.listed else self.ids[key]
        return None

    def mark_listed(self, path: Path) -> None:
        self.listed.add(path_key(path))

    def add(self, path: Path) -> None:
        self.paths.add(path_key(path))
        self.stems.add(stem_key(path))
        self.listed.add(path_key(path))


# ==========================================
# REKORDBOX
# ==========================================
def ensure_all_playlist(db: MasterDatabase, dry_run: bool):
    """'Tracks/All' (wird bei Bedarf angelegt; im Probelauf ggf. None)."""
    folders = [p for p in db.get_playlist(Name=FOLDER_NAME).all() if p.is_folder]
    if len(folders) > 1:
        sys.exit(f"Fehler: {len(folders)} Rekordbox-Ordner namens '{FOLDER_NAME}' gefunden, erwartet höchstens 1.")
    tracks = folders[0] if folders else None
    playlist = find_child(db, tracks, PLAYLIST_NAME, is_folder=False)
    if playlist is not None or dry_run:
        return playlist
    if tracks is None:
        print(f"[+] Ordner angelegt: {FOLDER_NAME}")
        tracks = db.create_playlist_folder(FOLDER_NAME)
    print(f"[+] Wiedergabeliste angelegt: {FOLDER_NAME}/{PLAYLIST_NAME}")
    return db.create_playlist(PLAYLIST_NAME, parent=tracks)


def get_or_add(db: MasterDatabase, kind: str, name: str):
    """ID von Künstler/Album/Genre/Label mit diesem Namen; legt ihn bei Bedarf an. Leer -> None."""
    if not name:
        return None
    existing = getattr(db, f"get_{kind}")(Name=name).first()
    return (existing or getattr(db, f"add_{kind}")(name)).ID


def add_to_rekordbox(db: MasterDatabase, path: Path, tags: TrackTags):
    """Legt den Song mit den Infos aus den Tags in Rekordbox an."""
    return db.add_content(
        path,
        Title=tags.title,
        ArtistID=get_or_add(db, "artist", tags.artist),
        AlbumID=get_or_add(db, "album", tags.album),
        GenreID=get_or_add(db, "genre", tags.genre),
        LabelID=get_or_add(db, "label", tags.label),
        ISRC=tags.isrc or None,
        BPM=round(tags.bpm * 100),          # Rekordbox speichert BPM * 100
        Length=tags.length_s,
        TrackNo=tags.track_no or None,
        ReleaseYear=tags.year or None,
        SampleRate=tags.sample_rate,
        BitDepth=tags.bit_depth,
        BitRate=tags.bit_rate,
        ColorID=NO_COLOR,
        Rating=0,
        DeliveryControl="on",
    )


# ==========================================
# IMPORT
# ==========================================
def handle_known(path: Path, status: str, library: Library, dry_run: bool) -> str:
    """Song ist schon in Rekordbox: nichts ändern, nur übrig gebliebene FLAC wegräumen."""
    if status == KNOWN_NAME:
        print(f"[=] {path.name}: gleicher Song ist schon in Rekordbox (anderer Ordner) – übersprungen.")
    elif library.is_leftover_original(path) and not dry_run:
        # Original eines schon umgewandelten Songs (z. B. nach einem Abbruch)
        print(f"[✓] {path.name}: schon als AIFF in Rekordbox – Original ➔ {BACKUP_DIR}")
        move_to_backup(path)
    return status


def link_to_playlist(db: MasterDatabase, playlist, path: Path, content_id: str, library: Library,
                     dry_run: bool) -> str:
    """Song ist schon in der Rekordbox-Sammlung, fehlt aber in 'All': nur an 'All' anhängen."""
    print(f"[{'~' if dry_run else '✓'}] {path.name}: schon in der Sammlung, fehlte in {PLAYLIST_NAME} "
          f"➔ {PLAYLIST_NAME}", flush=True)
    if dry_run:
        return LINKED
    try:
        db.add_to_playlist(playlist, db.get_content(ID=content_id))
        db.commit()
    except Exception as error:
        db.rollback()
        print(f"    Fehler: {error} – übersprungen.")
        return FAILED
    library.mark_listed(path)
    return LINKED


def import_file(db: MasterDatabase, playlist, path: Path, library: Library, dry_run: bool) -> str:
    """Wandelt bei Bedarf um, legt den Song an und hängt ihn an 'All'. Gibt das Ergebnis zurück."""
    content_id = library.unlisted_content_id(path)
    if content_id is not None:
        return link_to_playlist(db, playlist, path, content_id, library, dry_run)
    status = library.status(path)
    if status is not None:
        return handle_known(path, status, library, dry_run)

    target = target_path(path)
    action = f"➔ {target.name} (AIFF) ➔ {PLAYLIST_NAME}" if target != path else f"➔ {PLAYLIST_NAME}"
    print(f"[{'~' if dry_run else '✓'}] {path.name} {action}", flush=True)
    if dry_run:
        return ADDED
    try:
        if target != path:
            to_aiff(path, read_tags(path).bit_depth)
        content = add_to_rekordbox(db, target, read_tags(target))
        db.add_to_playlist(playlist, content)
        db.commit()
    except Exception as error:
        db.rollback()
        print(f"    Fehler: {error} – übersprungen.")
        return FAILED
    if target != path:
        move_to_backup(path)
    library.add(target)
    return ADDED


def print_summary(results: Counter, dry_run: bool) -> None:
    verb = "würden aufgenommen" if dry_run else "aufgenommen"
    print(f"\n{results[ADDED]} neue Songs {verb} in '{FOLDER_NAME}/{PLAYLIST_NAME}'.")
    if results[LINKED]:
        print(f"{results[LINKED]} Songs waren schon in der Rekordbox-Sammlung, fehlten aber in "
              f"'{PLAYLIST_NAME}' – {verb}.")
    known = results[KNOWN_PATH] + results[KNOWN_NAME]
    if known:
        print(f"{known} Songs sind schon in Rekordbox und wurden nicht angefasst "
              f"({results[KNOWN_NAME]} davon aus einem anderen Ordner).")
    if results[FAILED]:
        print(f"{results[FAILED]} Songs mit Fehler übersprungen (siehe oben).")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Neue Songs aus einem Ordner nach Rekordbox 'Tracks/All' holen.")
    parser.add_argument("--quelle", required=True, type=Path, help="Ordner mit den neuen Songs")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source = args.quelle.expanduser().resolve()
    if not source.is_dir():
        sys.exit(f"Fehler: Quellordner '{source}' gibt es nicht.")
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    files = find_audio_files(source)
    print(f"== Audiodateien in '{source}': {len(files)}")
    if not files:
        return

    db = MasterDatabase()
    try:
        library = Library.from_db(db, ensure_all_playlist(db, dry_run=True))   # nur suchen
        todo = [path for path in files
                if library.status(path) is None or library.unlisted_content_id(path) is not None]
        if not args.dry_run and todo:
            print(f"Backup: {backup_database(db)}\n")
        playlist = ensure_all_playlist(db, args.dry_run or not todo)
        results = Counter(import_file(db, playlist, path, library, args.dry_run) for path in files)
        print_summary(results, args.dry_run)
        if args.dry_run:
            print("Probelauf – nichts wurde geändert.")
        elif results[ADDED]:
            print("Bitte in Rekordbox die neuen Songs analysieren lassen (Rechtsklick ➔ Titel analysieren).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
