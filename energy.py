"""Energie 1–10 pro Song – für den Set-Builder und Energie-Regeln in Profilen.

Quelle (in dieser Reihenfolge):
    1. manuell   – in der App gesetzt (energy_overrides.json in Application Support)
    2. mik       – Mixed-In-Key-Wert im Kommentar, z. B. "11A - Energy 7"
    3. auto      – aus der Rekordbox-Analyse berechnet:
                   3-Band-Wellenform (PWV7): Lautheit und "Drive" (Anteil des Songs, der voll aufdreht),
                   Phrasen-Stimmung (High/Mid/Low) und BPM. Jedes Merkmal wird innerhalb deiner
                   Bibliothek eingeordnet (Rang) und gewichtet – die Energie ist also relativ zu deiner
                   Sammlung: 1 = ruhigste 10 %, 10 = energiereichste 10 %.
Songs ohne Analyse und ohne Wert haben keine Energie (0).

Die Merkmale werden je Analysedatei zwischengespeichert (energy_cache.json), weitere Läufe sind schnell.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np

from profiles import profile_dir

SOURCE_MANUAL = "manuell"
SOURCE_MIK = "mik"
SOURCE_AUTO = "auto"
OVERRIDES_FILE_NAME = "energy_overrides.json"
CACHE_FILE_NAME = "energy_cache.json"
CACHE_VERSION = 2

MIN_ENERGY, MAX_ENERGY = 1, 10
MIK_PATTERN = re.compile(r"(?<![a-z])energy\s*(\d{1,2})\b", re.IGNORECASE)
# Gewichte der Merkmale (Summe 1)
WEIGHTS = {"loudness": 0.3, "drive": 0.3, "bpm": 0.25, "mood": 0.15}
# Phrasen-Stimmung der Rekordbox-Analyse: 1 = High, 2 = Mid, 3 = Low (0 = unbekannt)
MOOD_SCORE = {1: 1.0, 2: 0.5, 3: 0.0}
# Intro und Outro zählen nicht: nur der Mittelteil des Songs (Anteile)
BODY_START, BODY_END = 0.1, 0.9
# Ab diesem Anteil des lautesten Pegels (95. Perzentil) gilt ein Moment als "voll aufgedreht"
DRIVE_THRESHOLD = 0.6


@dataclass(frozen=True)
class Features:
    bpm: int
    loudness: float
    drive: float
    mood: int = 0


class EnergyValue(NamedTuple):
    energy: int
    source: str
    score: float   # 0–1, feiner als die Energie (für relative Energie im Set-Builder)


@dataclass(frozen=True)
class EnergyInput:
    id: str
    comment: str | None
    features: Features | None


def parse_mik_energy(comment: str | None) -> int | None:
    """Energie aus einem Mixed-In-Key-Kommentar ("… Energy 7"), sonst None."""
    match = MIK_PATTERN.search(comment or "")
    if not match:
        return None
    value = int(match.group(1))
    return value if MIN_ENERGY <= value <= MAX_ENERGY else None


def waveform_features(bands: np.ndarray) -> tuple[float, float] | None:
    """(Lautheit, Drive) aus der 3-Band-Wellenform (Zeilen = Zeitpunkte, Spalten = Bänder)."""
    if bands.size == 0:
        return None
    total = bands.astype(np.float64).sum(axis=1)
    body = total[int(len(total) * BODY_START):int(len(total) * BODY_END)]
    if body.size == 0:
        body = total
    peak = float(np.percentile(body, 95)) or 1.0
    return float(body.mean()), float((body >= DRIVE_THRESHOLD * peak).mean())


def _ranks(values: list[float]) -> list[float]:
    """Rang jedes Werts in [0, 1]; gleiche Werte bekommen denselben (mittleren) Rang."""
    if len(values) < 2:
        return [0.5] * len(values)
    order = sorted(values)
    result = []
    for value in values:
        below = np.searchsorted(order, value, side="left")
        equal = np.searchsorted(order, value, side="right") - below
        result.append((below + (equal - 1) / 2) / (len(values) - 1))
    return result


def _to_energy(rank: float) -> int:
    return min(MAX_ENERGY, MIN_ENERGY + int(rank * MAX_ENERGY))


def _fixed_score(energy: int) -> float:
    """Score für feste Werte (manuell, MIK) – Mitte des Energie-Zehntels."""
    return (energy - 0.5) / MAX_ENERGY


def resolve_energies(items: list[EnergyInput], overrides: dict[str, int]) -> dict[str, EnergyValue]:
    """{Song-ID: (Energie, Quelle)} – Songs ohne jede Angabe fehlen."""
    analysed = [i for i in items if i.features is not None]
    columns = {
        "loudness": _ranks([i.features.loudness for i in analysed]),
        "drive": _ranks([i.features.drive for i in analysed]),
        "bpm": _ranks([float(i.features.bpm) for i in analysed]),
        "mood": [MOOD_SCORE.get(i.features.mood, 0.5) for i in analysed],
    }
    combined = [sum(WEIGHTS[name] * columns[name][index] for name in WEIGHTS) for index in range(len(analysed))]
    auto = {i.id: rank for i, rank in zip(analysed, _ranks(combined))}

    result: dict[str, EnergyValue] = {}
    for i in items:
        manual = overrides.get(i.id)
        mik = parse_mik_energy(i.comment)
        if manual is not None and MIN_ENERGY <= manual <= MAX_ENERGY:
            result[i.id] = EnergyValue(manual, SOURCE_MANUAL, _fixed_score(manual))
        elif mik is not None:
            result[i.id] = EnergyValue(mik, SOURCE_MIK, _fixed_score(mik))
        elif i.id in auto:
            result[i.id] = EnergyValue(_to_energy(auto[i.id]), SOURCE_AUTO, auto[i.id])
    return result


# ==========================================
# DATEIEN
# ==========================================
def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_overrides(path: Path | None = None) -> dict[str, int]:
    data = _read_json(path or profile_dir() / OVERRIDES_FILE_NAME)
    return {str(k): v for k, v in data.items() if isinstance(v, int) and not isinstance(v, bool)}


def _save_cache(cache: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": CACHE_VERSION, "songs": cache}), encoding="utf-8")
    tmp.replace(path)


# ==========================================
# REKORDBOX
# ==========================================
def _read_analysis(db, content) -> dict | None:
    """Merkmale aus den Analysedateien (2EX: Wellenform, EXT: Phrasen-Stimmung)."""
    ex2 = db.read_anlz_file(content, "2EX")
    if ex2 is None or "PWV7" not in [t.type for t in ex2.tags]:
        return None
    wave = ex2.get_tag("PWV7").struct.content
    bands = np.frombuffer(bytes(wave.entries), dtype=np.uint8).reshape(-1, wave.len_entry_bytes)[:, :3]
    features = waveform_features(bands)
    if features is None:
        return None
    mood = 0
    ext = db.read_anlz_file(content, "EXT")
    if ext is not None and "PSSI" in [t.type for t in ext.tags]:
        mood = int(ext.get_tag("PSSI").struct.content.mood)
    return {"loudness": features[0], "drive": features[1], "mood": mood}


def _cache_key(db, content) -> str | None:
    if not content.Analysed or not content.AnalysisDataPath:
        return None
    paths = [db.get_anlz_path(content, kind) for kind in ("2EX", "EXT")]
    if paths[0] is None or not Path(paths[0]).exists():
        return None
    # Beide Dateien: Wellenform (2EX) und Phrasen-Stimmung (EXT)
    return "|".join(f"{p}:{Path(p).stat().st_mtime_ns}" for p in paths if p is not None and Path(p).exists())


def song_features(db, content, cache: dict) -> Features | None:
    """Merkmale eines Songs – aus dem Zwischenspeicher oder frisch aus der Analyse."""
    key = _cache_key(db, content)
    if key is None:
        return None
    entry = cache.get(str(content.ID))
    if not entry or entry.get("key") != key:
        try:
            values = _read_analysis(db, content)
        except Exception as error:  # kaputte Analysedatei: Song bekommt nur keine Auto-Energie
            print(f"[i] Analyse von Song {content.ID} nicht lesbar: {error}")
            values = None
        entry = {"key": key, **(values or {"missing": True})}
        cache[str(content.ID)] = entry
    if entry.get("missing"):
        return None
    return Features(round((content.BPM or 0) / 100), entry["loudness"], entry["drive"], entry.get("mood", 0))


def load_energies(db, songs: list, directory: Path | None = None) -> dict[str, EnergyValue]:
    """Energie aller Songs (Rang innerhalb dieser Songs). Aktualisiert den Zwischenspeicher."""
    directory = directory or profile_dir()
    cache_path = directory / CACHE_FILE_NAME
    stored = _read_json(cache_path)
    cache = dict(stored.get("songs", {})) if stored.get("version") == CACHE_VERSION else {}
    items = [EnergyInput(str(c.ID), c.Commnt, song_features(db, c, cache)) for c in songs]
    if cache != stored.get("songs"):
        _save_cache(cache, cache_path)
    return resolve_energies(items, load_overrides(directory / OVERRIDES_FILE_NAME))
