"""Sortiert "Tracks/All" nach dem Standardprofil (oder einem gewählten Profil).

- Gridline-Profil: wie bisher Genre- und BPM-Ordner (sort_rekordbox_playlist.py).
- Eigenes Profil: Ordner "Tracks/<Profilname>/" mit den Listen aus den Regeln des Profils,
  dazu "Nicht zugeordnet" für Songs, auf die keine Regel passt. Die Genre-Ordner bleiben
  dabei unverändert.

Die Profile legt die App an (siehe profiles.py). Abgleich wie bei der Genre-Sortierung:
fehlende Songs kommen dazu, Songs aus "All", die nicht (mehr) passen, fliegen raus; Songs, die
du von außerhalb hineinziehst, bleiben. Benennst du in der App einen Ordner oder eine Liste um,
wird sie in Rekordbox umbenannt. Gelöschte Einträge bleiben in Rekordbox stehen und werden nur
gemeldet. Songs, die zum ersten Mal im Profil landen, kommen zusätzlich in "Neu" (nicht beim
allerersten Lauf eines Profils – sonst wäre die ganze Sammlung "neu").

Beispiele:
    python sort_by_profile.py --dry-run
    python sort_by_profile.py --profil 3F2A…      # bestimmtes Profil statt des Standards
"""
import argparse
import sys
from dataclasses import dataclass

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

import sort_rekordbox_playlist
from energy import load_energies
from genre_config import FOLDER_NAME, NEW_PLAYLIST_NAME, PLAYLIST_NAME
from profiles import (
    GRIDLINE_PROFILE_ID,
    UNMATCHED_PLAYLIST_NAME,
    Profile,
    ProfileError,
    Rules,
    SongFacts,
    load_state,
    load_store,
    profile_state,
    profile_uses_energy,
    rules_match,
    save_state,
)
from sort_rekordbox_playlist import (
    backup_database,
    clean_genre,
    ensure_folder,
    find_child,
    find_folder,
    load_songs,
    main_genre,
    playlist_song_ids,
    sync_new_playlist,
    sync_playlist,
)

UNMATCHED_ID = "__unmatched__"


# ==========================================
# PLANUNG (ohne Rekordbox)
# ==========================================
@dataclass(frozen=True)
class PlannedList:
    entry_id: str
    folder: str | None      # Unterordner im Profil-Ordner, None = direkt im Profil-Ordner
    name: str
    song_ids: list[str]

    @property
    def label(self) -> str:
        return f"{self.folder}/{self.name}" if self.folder else self.name


def song_facts(content, energy: int = 0) -> SongFacts:
    """Regel-relevante Daten eines Rekordbox-Songs (Energie aus energy.load_energies)."""
    genre = clean_genre(content.Genre.Name if content.Genre else None)
    return SongFacts(
        id=str(content.ID),
        genre=genre,
        main_genre=main_genre(genre),
        bpm=round((content.BPM or 0) / 100),
        key=content.Key.ScaleName if content.Key else "",
        rating=int(content.Rating or 0),
        year=int(content.ReleaseYear or 0),
        my_tags=tuple(content.MyTagNames or ()),
        energy=energy,
    )


def _matching(rules: Rules, songs: list[SongFacts]) -> list[str]:
    return [s.id for s in songs if rules_match(rules, s)]


def assign_songs(profile: Profile, songs: list[SongFacts]) -> list[PlannedList]:
    """Welche Songs in welche Liste des Profils gehören (Reihenfolge wie in "All")."""
    planned: list[PlannedList] = []
    for folder in profile.folders:
        if not folder.playlists:
            planned.append(PlannedList(folder.id, None, folder.name, _matching(folder.rules, songs)))
            continue
        for playlist in folder.playlists:
            ids = _matching(folder.rules.combined(playlist.rules), songs)
            planned.append(PlannedList(playlist.id, folder.name, playlist.name, ids))
    placed = {song_id for p in planned for song_id in p.song_ids}
    unmatched = [s.id for s in songs if s.id not in placed]
    return planned + [PlannedList(UNMATCHED_ID, None, UNMATCHED_PLAYLIST_NAME, unmatched)]


def entry_renames(state: dict, profile: Profile) -> dict[str, str]:
    """{Eintrags-ID: alter Name} für Ordner/Listen, die seit dem letzten Lauf umbenannt wurden."""
    old_names = state.get("entries") or {}
    current = profile_state(profile)["entries"]
    return {entry_id: old_names[entry_id] for entry_id, name in current.items()
            if old_names.get(entry_id) not in (None, name)}


# ==========================================
# REKORDBOX
# ==========================================
def rename_if_needed(db: MasterDatabase, parent, old: str, new: str, is_folder: bool, dry_run: bool) -> bool:
    """Benennt `old` in `new` um. False, wenn es `new` schon als anderen Eintrag gibt (dann bleibt alles).

    Fehlt `old` (schon umbenannt oder von Hand gelöscht), gibt es nichts zu tun -> True.
    Nur Groß-/Kleinschreibung geändert: `new` findet denselben Eintrag – wird trotzdem umbenannt.
    """
    item = find_child(db, parent, old, is_folder)
    if item is None or item.Name == new:
        return True
    target = find_child(db, parent, new, is_folder)
    if target is not None and target.ID != item.ID:
        print(f"[!] '{old}' nicht in '{new}' umbenannt: '{new}' gibt es schon. Bitte in Rekordbox klären.")
        return False
    print(f"[{'~' if dry_run else '✓'}] umbenannt: '{old}' ➔ '{new}'")
    if not dry_run:
        db.rename_playlist(item, new)
    return True


def apply_renames(db: MasterDatabase, tracks, profile: Profile, state: dict,
                  dry_run: bool) -> tuple[dict[str, str], str | None]:
    """Benennt um, was in der App umbenannt wurde. Gibt (fehlgeschlagene {ID: alter Name},
    alter Profilname, falls dessen Umbenennung fehlschlug) zurück."""
    old_profile_name = state.get("name")
    profile_failed = None
    if old_profile_name and old_profile_name != profile.name:
        if not rename_if_needed(db, tracks, old_profile_name, profile.name, True, dry_run):
            profile_failed = old_profile_name
    renames = entry_renames(state, profile)
    failed: dict[str, str] = {}
    if not renames or profile_failed:
        return failed, profile_failed
    profile_folder = find_child(db, tracks, profile.name, is_folder=True)
    for folder in profile.folders:
        if folder.id in renames and not rename_if_needed(
                db, profile_folder, renames[folder.id], folder.name, bool(folder.playlists), dry_run):
            failed[folder.id] = renames[folder.id]
        sub_folder = find_child(db, profile_folder, folder.name, is_folder=True)
        for playlist in folder.playlists:
            if playlist.id in renames and not rename_if_needed(
                    db, sub_folder, renames[playlist.id], playlist.name, False, dry_run):
                failed[playlist.id] = renames[playlist.id]
    return failed, profile_failed


def state_after(profile: Profile, failed: dict[str, str], old_profile_name: str | None) -> dict:
    """Zustand nach dem Lauf: fehlgeschlagene Umbenennungen behalten den alten Namen (nächstes Mal neu)."""
    state = profile_state(profile)
    return {"name": old_profile_name or state["name"], "entries": {**state["entries"], **failed}}


def name_conflict(name: str, songs: list[SongFacts], existing: str | None, is_owned: bool) -> str | None:
    """Grund, warum das Profil nicht unter `Tracks/<name>` angelegt werden darf (sonst None).

    existing: 'folder'/'playlist', wenn es in "Tracks" schon einen Eintrag mit dem Namen gibt.
    is_owned: Gridline hat das Profil schon einmal angewendet (der Ordner gehört ihm).
    """
    if name.casefold() in {s.main_genre.casefold() for s in songs}:
        return f"'{name}' heißt wie ein Genre in deiner Bibliothek – bitte das Profil umbenennen."
    if existing == "playlist":
        return f"In '{FOLDER_NAME}' gibt es schon eine Wiedergabeliste '{name}' – bitte das Profil umbenennen."
    if existing == "folder" and not is_owned:
        return (f"In '{FOLDER_NAME}' gibt es schon einen Ordner '{name}', den Gridline nicht angelegt hat – "
                "bitte das Profil umbenennen oder den Ordner in Rekordbox löschen.")
    return None


def check_name(db: MasterDatabase, tracks, profile: Profile, songs: list[SongFacts], state: dict) -> None:
    """Bricht ab, bevor ein fremder Ordner oder ein Genre übernommen würde."""
    owned_name = state.get("name") or ""
    is_owned = owned_name.casefold() == profile.name.casefold()
    if find_child(db, tracks, profile.name, is_folder=False) is not None:
        existing = "playlist"
    elif find_child(db, tracks, profile.name, is_folder=True) is not None:
        existing = "folder"
    else:
        existing = None
    problem = name_conflict(profile.name, songs, existing, is_owned)
    if problem:
        sys.exit(f"Fehler: {problem}")


def report_unmanaged(db: MasterDatabase, profile_folder, planned: list[PlannedList]) -> None:
    if profile_folder is None:
        return
    wanted = {(p.folder or p.name).casefold() for p in planned}
    extra = [c.Name for c in db.get_playlist(ParentID=profile_folder.ID).all() if c.Name.casefold() not in wanted]
    if extra:
        print(f"\n[i] Nicht mehr im Profil (bleibt unverändert, ggf. selbst löschen): {', '.join(extra)}")


def sync_profile(db: MasterDatabase, tracks, profile: Profile, songs: list, state: dict,
                 clear_new: bool, dry_run: bool) -> tuple[int, dict]:
    """Gleicht den Profil-Ordner ab. Gibt (hinzugefügte Einträge, neuer Sync-Zustand) zurück."""
    energies = load_energies(db, songs) if profile_uses_energy(profile) else {}
    facts = [song_facts(c, energies[str(c.ID)].energy if str(c.ID) in energies else 0) for c in songs]
    check_name(db, tracks, profile, facts, state)
    failed, profile_failed = apply_renames(db, tracks, profile, state, dry_run)
    if profile_failed:
        sys.exit("Abbruch: Der Profil-Ordner konnte nicht umbenannt werden (siehe oben).")
    by_id = {str(c.ID): c for c in songs}
    planned = assign_songs(profile, facts)

    existing = find_child(db, tracks, profile.name, is_folder=True)
    known_ids = playlist_song_ids(db, existing) if existing is not None else set()
    new_songs = [c for c in songs if str(c.ID) not in known_ids] if existing is not None else []
    sync_new_playlist(db, tracks, new_songs, clear_new, dry_run)

    profile_folder = ensure_folder(db, tracks, profile.name, dry_run)
    all_ids = set(by_id)
    added = 0
    for item in planned:
        parent = ensure_folder(db, profile_folder, item.folder, dry_run) if item.folder else profile_folder
        added += sync_playlist(db, parent, item.name, [by_id[i] for i in item.song_ids], all_ids, dry_run,
                               label=f"{profile.name}/{item.label}")
    report_unmanaged(db, profile_folder, planned)
    return added, state_after(profile, failed, None)


# ==========================================
# START
# ==========================================
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rekordbox: 'Tracks/All' nach dem Standardprofil sortieren.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    parser.add_argument("--neu-leeren", action="store_true",
                        help=f"'{NEW_PLAYLIST_NAME}' vorher leeren (danach nur die Songs dieses Laufs)")
    parser.add_argument("--profil", help="ID des Profils (Standard: das in der App gewählte Standardprofil)")
    return parser.parse_args(argv)


def run_custom(profile: Profile, args: argparse.Namespace) -> None:
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")
    state = load_state()
    db = MasterDatabase()
    try:
        tracks = find_folder(db, FOLDER_NAME)
        songs = load_songs(db, tracks, PLAYLIST_NAME)
        print(f"Profil '{profile.name}': {len(songs)} Songs aus '{FOLDER_NAME}/{PLAYLIST_NAME}'\n")
        if not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")
        added, new_state = sync_profile(db, tracks, profile, songs, state.get(profile.id, {}),
                                        args.neu_leeren, args.dry_run)
        if args.dry_run:
            print(f"\nProbelauf – würde {added} Einträge hinzufügen. Nichts wurde geändert.")
            return
        db.commit()
        save_state({**state, profile.id: new_state})
        print(f"\nFertig! {added} Einträge in '{FOLDER_NAME}/{profile.name}' hinzugefügt.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    try:
        store = load_store()
    except ProfileError as error:
        sys.exit(f"Fehler in den Profilen: {error}")

    profile_id = args.profil or store.default_profile
    if profile_id == GRIDLINE_PROFILE_ID:
        print("Profil: Gridline (Genre & BPM)\n")
        passthrough = [flag for flag, on in (("--dry-run", args.dry_run), ("--neu-leeren", args.neu_leeren)) if on]
        sort_rekordbox_playlist.main(passthrough)
        return
    profile = store.find(profile_id)
    if profile is None:
        sys.exit(f"Fehler: Profil '{profile_id}' gibt es nicht.")
    run_custom(profile, args)


if __name__ == "__main__":
    main()
