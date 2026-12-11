"""Profile: eigene Ordnerstrukturen mit Regeln, nach denen Gridline "Tracks/All" einsortiert.

Die Profile legt die App an (Bereich "Sets & Profile") und speichert sie als JSON:
    ~/Library/Application Support/Gridline/profiles.json   (für Tests: GRIDLINE_PROFILE_DIR)

    {
      "version": 1,
      "default_profile": "gridline",            # oder die ID eines eigenen Profils
      "profiles": [
        {"id": "…", "name": "Club", "folders": [
          {"id": "…", "name": "Warm-up", "rules": {"bpm_max": 122}},                 # eine Liste
          {"id": "…", "name": "Peak", "rules": {"genres": ["Techno"]}, "playlists": [  # Ordner mit Listen
            {"id": "…", "name": "130-134 BPM", "rules": {"bpm_min": 130, "bpm_max": 134}}
          ]}
        ]}
      ]
    }

"gridline" ist das eingebaute Gridline-Profil (Genre- und BPM-Ordner aus genre_config.py).
Regeln (alle optional, alle müssen gelten): genres, bpm_min, bpm_max, keys, rating_min,
year_min, year_max, my_tags, energy_min, energy_max (Energie 1–10, siehe energy.py). Dieselbe Logik steckt in der App (ProfileRules.swift) –
tests/fixtures/rule_cases.json prüft, dass beide gleich entscheiden.
"""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from genre_config import GENRE_GROUPS, NEW_PLAYLIST_NAME, PLAYLIST_NAME, SETS_FOLDER_NAME, UNKNOWN_GENRE

GRIDLINE_PROFILE_ID = "gridline"
STORE_VERSION = 1
STORE_FILE_NAME = "profiles.json"
STATE_FILE_NAME = "profile_sync_state.json"
# Liste im Profil-Ordner für Songs, auf die keine Regel passt
UNMATCHED_PLAYLIST_NAME = "Nicht zugeordnet"
# Steht in sort_rekordbox_playlist; hier wiederholt, um Import-Zyklen zu vermeiden
UNANALYSED_PLAYLIST_NAME = "Nicht analysiert"

RESERVED_PROFILE_NAMES = {
    name.casefold()
    for name in (PLAYLIST_NAME, NEW_PLAYLIST_NAME, SETS_FOLDER_NAME, UNANALYSED_PLAYLIST_NAME, UNKNOWN_GENRE)
} | {genre.casefold() for genre in GENRE_GROUPS}

RULE_KEYS = {"genres", "bpm_min", "bpm_max", "keys", "rating_min", "year_min", "year_max", "my_tags",
             "energy_min", "energy_max"}
# Platzhalter, wenn sich zwei Werte-Listen nicht überschneiden: passt auf keinen Song
NO_OVERLAP = "\0keine-Überschneidung"


class ProfileError(Exception):
    """Profil-Datei ist ungültig – mit verständlicher Meldung."""


# ==========================================
# REGELN
# ==========================================
@dataclass(frozen=True)
class SongFacts:
    """Was die Regeln über einen Song wissen müssen (unabhängig von pyrekordbox)."""
    id: str
    genre: str
    main_genre: str
    bpm: int = 0
    key: str = ""
    rating: int = 0
    year: int = 0
    my_tags: tuple[str, ...] = ()
    energy: int = 0

    @classmethod
    def from_dict(cls, data: dict) -> "SongFacts":
        return cls(
            id=str(data["id"]),
            genre=data.get("genre") or "",
            main_genre=data.get("main_genre") or "",
            bpm=int(data.get("bpm") or 0),
            key=data.get("key") or "",
            rating=int(data.get("rating") or 0),
            year=int(data.get("year") or 0),
            my_tags=tuple(data.get("my_tags") or ()),
            energy=int(data.get("energy") or 0),
        )

    def to_dict(self) -> dict:
        return {"id": self.id, "genre": self.genre, "main_genre": self.main_genre, "bpm": self.bpm,
                "key": self.key, "rating": self.rating, "year": self.year, "my_tags": list(self.my_tags),
                "energy": self.energy}


@dataclass(frozen=True)
class Rules:
    genres: tuple[str, ...] = ()
    bpm_min: int | None = None
    bpm_max: int | None = None
    keys: tuple[str, ...] = ()
    rating_min: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    my_tags: tuple[str, ...] = ()
    energy_min: int | None = None
    energy_max: int | None = None

    @property
    def uses_energy(self) -> bool:
        return self.energy_min is not None or self.energy_max is not None

    @classmethod
    def from_dict(cls, data: dict | None) -> "Rules":
        data = data or {}
        unknown = set(data) - RULE_KEYS
        if unknown:
            raise ProfileError(f"Unbekannte Regel(n): {', '.join(sorted(unknown))}")
        rules = cls(
            genres=_text_list(data.get("genres"), "genres"),
            bpm_min=_optional_int(data.get("bpm_min"), "bpm_min"),
            bpm_max=_optional_int(data.get("bpm_max"), "bpm_max"),
            keys=_text_list(data.get("keys"), "keys"),
            rating_min=_optional_int(data.get("rating_min"), "rating_min"),
            year_min=_optional_int(data.get("year_min"), "year_min"),
            year_max=_optional_int(data.get("year_max"), "year_max"),
            my_tags=_text_list(data.get("my_tags"), "my_tags"),
            energy_min=_optional_int(data.get("energy_min"), "energy_min"),
            energy_max=_optional_int(data.get("energy_max"), "energy_max"),
        )
        for low, high, label in ((rules.bpm_min, rules.bpm_max, "BPM"), (rules.year_min, rules.year_max, "Jahr"),
                                 (rules.energy_min, rules.energy_max, "Energie")):
            if low is not None and high is not None and low > high:
                raise ProfileError(f"{label}: Minimum {low} ist größer als Maximum {high}")
        return rules

    def combined(self, inner: "Rules") -> "Rules":
        """Regeln eines Ordners plus die einer Liste darin (beide müssen gelten)."""
        return Rules(
            genres=_intersect(self.genres, inner.genres),
            bpm_min=_pick(max, self.bpm_min, inner.bpm_min),
            bpm_max=_pick(min, self.bpm_max, inner.bpm_max),
            keys=_intersect(self.keys, inner.keys),
            rating_min=_pick(max, self.rating_min, inner.rating_min),
            year_min=_pick(max, self.year_min, inner.year_min),
            year_max=_pick(min, self.year_max, inner.year_max),
            my_tags=_intersect(self.my_tags, inner.my_tags),
            energy_min=_pick(max, self.energy_min, inner.energy_min),
            energy_max=_pick(min, self.energy_max, inner.energy_max),
        )


def _text_list(value, key: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ProfileError(f"Regel '{key}' muss eine Liste von Texten sein")
    return tuple(v.strip() for v in value if v.strip())


def _optional_int(value, key: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProfileError(f"Regel '{key}' muss eine ganze Zahl sein")
    return value


def _pick(choose, a: int | None, b: int | None) -> int | None:
    values = [v for v in (a, b) if v is not None]
    return choose(values) if values else None


def _intersect(outer: tuple[str, ...], inner: tuple[str, ...]) -> tuple[str, ...]:
    """Beide gesetzt: nur gemeinsame Werte (Groß-/Kleinschreibung egal); sonst der gesetzte."""
    if not outer or not inner:
        return outer or inner
    inner_keys = _folded(inner)
    common = tuple(v for v in outer if v.casefold() in inner_keys)
    return common or (NO_OVERLAP,)


def _in_range(value: int, low: int | None, high: int | None) -> bool:
    if low is None and high is None:
        return True
    if not value:  # unbekannt (0) passt nie, wenn ein Bereich gefordert ist
        return False
    return (low is None or value >= low) and (high is None or value <= high)


def _folded(values) -> set[str]:
    return {v.casefold() for v in values}


def rules_match(rules: Rules, song: SongFacts) -> bool:
    """True, wenn der Song alle gesetzten Regeln erfüllt."""
    if rules.genres and not _folded(rules.genres) & _folded((song.genre, song.main_genre)):
        return False
    if not _in_range(song.bpm, rules.bpm_min, rules.bpm_max):
        return False
    if rules.keys and song.key.casefold() not in _folded(rules.keys):
        return False
    if rules.rating_min is not None and song.rating < rules.rating_min:
        return False
    if not _in_range(song.year, rules.year_min, rules.year_max):
        return False
    if rules.my_tags and not _folded(rules.my_tags) & _folded(song.my_tags):
        return False
    if not _in_range(song.energy, rules.energy_min, rules.energy_max):
        return False
    return True


# ==========================================
# PROFILE
# ==========================================
@dataclass(frozen=True)
class PlaylistSpec:
    id: str
    name: str
    rules: Rules = field(default_factory=Rules)


@dataclass(frozen=True)
class FolderSpec:
    """Ohne playlists: eine einzelne Liste. Mit playlists: Rekordbox-Ordner mit diesen Listen."""
    id: str
    name: str
    rules: Rules = field(default_factory=Rules)
    playlists: tuple[PlaylistSpec, ...] = ()


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    folders: tuple[FolderSpec, ...] = ()


def profile_uses_energy(profile: "Profile") -> bool:
    return any(f.rules.uses_energy or any(p.rules.uses_energy for p in f.playlists) for f in profile.folders)


@dataclass(frozen=True)
class ProfileStore:
    default_profile: str = GRIDLINE_PROFILE_ID
    profiles: tuple[Profile, ...] = ()

    def find(self, profile_id: str) -> Profile | None:
        return next((p for p in self.profiles if p.id == profile_id), None)


def _name(data: dict, what: str) -> str:
    name = " ".join(str(data.get("name") or "").split())
    if not name:
        raise ProfileError(f"{what} ohne Namen")
    return name


def _id(data: dict, what: str) -> str:
    value = str(data.get("id") or "").strip()
    if not value:
        raise ProfileError(f"{what} ohne ID")
    return value


def _check_unique(names: list[str], where: str) -> None:
    seen: set[str] = set()
    for name in names:
        if name.casefold() in seen:
            raise ProfileError(f"Name '{name}' kommt in {where} doppelt vor")
        seen.add(name.casefold())


def _rules(data: dict, where: str) -> Rules:
    try:
        return Rules.from_dict(data.get("rules"))
    except ProfileError as error:
        raise ProfileError(f"{where}: {error}") from error


def _parse_playlist(data: dict, where: str) -> PlaylistSpec:
    name = _name(data, f"Liste in {where}")
    return PlaylistSpec(id=_id(data, f"Liste '{name}'"), name=name, rules=_rules(data, f"'{name}'"))


def _parse_folder(data: dict, profile_name: str) -> FolderSpec:
    name = _name(data, f"Ordner in Profil '{profile_name}'")
    playlists = tuple(_parse_playlist(p, f"'{name}'") for p in data.get("playlists") or [])
    _check_unique([p.name for p in playlists], f"Ordner '{name}'")
    return FolderSpec(id=_id(data, f"Ordner '{name}'"), name=name, rules=_rules(data, f"'{name}'"),
                      playlists=playlists)


def _parse_profile(data: dict) -> Profile:
    name = _name(data, "Profil")
    if name.casefold() in RESERVED_PROFILE_NAMES:
        raise ProfileError(f"Profilname '{name}' ist schon für eine Gridline-Liste oder ein Genre vergeben")
    folders = tuple(_parse_folder(f, name) for f in data.get("folders") or [])
    folder_names = [f.name for f in folders]
    _check_unique(folder_names, f"Profil '{name}'")
    if UNMATCHED_PLAYLIST_NAME.casefold() in _folded(folder_names):
        raise ProfileError(f"'{UNMATCHED_PLAYLIST_NAME}' ist in Profilen reserviert")
    return Profile(id=_id(data, f"Profil '{name}'"), name=name, folders=folders)


def parse_store(data: dict) -> ProfileStore:
    if not isinstance(data, dict):
        raise ProfileError("Profil-Datei: unerwartetes Format")
    if data.get("version", STORE_VERSION) > STORE_VERSION:
        raise ProfileError("Profil-Datei stammt aus einer neueren Gridline-Version")
    profiles = tuple(_parse_profile(p) for p in data.get("profiles") or [])
    _check_unique([p.name for p in profiles], "den Profilen")
    _check_unique([p.id for p in profiles], "den Profil-IDs")
    default = data.get("default_profile") or GRIDLINE_PROFILE_ID
    if default != GRIDLINE_PROFILE_ID and not any(p.id == default for p in profiles):
        raise ProfileError(f"Standardprofil '{default}' gibt es nicht")
    return ProfileStore(default_profile=default, profiles=profiles)


def profile_dir() -> Path:
    override = os.environ.get("GRIDLINE_PROFILE_DIR")
    if override:
        return Path(override)
    return Path.home() / "Library" / "Application Support" / "Gridline"


def load_store(path: Path | None = None) -> ProfileStore:
    """Liest die Profile; ohne Datei gilt das Gridline-Profil."""
    path = path or profile_dir() / STORE_FILE_NAME
    if not path.exists():
        return ProfileStore()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ProfileError(f"Profil-Datei {path} ist nicht lesbar: {error}") from error
    return parse_store(data)


def profile_folder_names(store: ProfileStore) -> set[str]:
    """Namen (casefold) aller Profil-Ordner in "Tracks" – die Genre-Sortierung lässt sie in Ruhe."""
    return {p.name.casefold() for p in store.profiles}


# ==========================================
# SYNC-ZUSTAND (für Umbenennungen)
# ==========================================
def load_state(path: Path | None = None) -> dict:
    """{profil_id: {"name": letzter Name, "entries": {id: letzter Name}}}; kaputt/fehlend -> {}."""
    path = path or profile_dir() / STATE_FILE_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict, path: Path | None = None) -> None:
    path = path or profile_dir() / STATE_FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def owned_profile_folder_names(path: Path | None = None) -> set[str]:
    """Namen (casefold) der Profil-Ordner, die Gridline in "Tracks" tatsächlich angelegt hat.

    Die Genre-Sortierung lässt genau diese Ordner in Ruhe. Bewusst aus dem Sync-Zustand und nicht
    aus profiles.json: so blockiert eine kaputte Profil-Datei die Genre-Sortierung nie, und ein
    noch nie angewendetes Profil hält kein Genre fest.
    """
    names = set()
    for entry in load_state(path).values():
        name = entry.get("name") if isinstance(entry, dict) else None
        if isinstance(name, str) and name.strip():
            names.add(" ".join(name.split()).casefold())
    return names


def profile_state(profile: Profile) -> dict:
    """Namen, unter denen das Profil gerade in Rekordbox steht."""
    entries = {f.id: f.name for f in profile.folders}
    entries |= {p.id: p.name for f in profile.folders for p in f.playlists}
    return {"name": profile.name, "entries": entries}
