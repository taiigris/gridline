"""Verlustfreies Umwandeln in AIFF mit dem in macOS eingebauten afconvert (kein ffmpeg nötig).

Wird von convert_flac_to_aiff.py und import_tracks.py benutzt:
    - to_aiff(): schreibt aus einer FLAC die AIFF, übernimmt Tags und Cover und prüft, dass
      das Audio Sample für Sample identisch ist.
    - to_cdj_aiff(): macht aus Dateien, die CDJs nicht abspielen (z. B. 32-Bit-Float-WAV), eine
      AIFF mit 24 Bit (für check_export.py).
    - move_to_backup(): verschiebt das Original nach BACKUP_DIR (wird nie gelöscht).
    - read_tags(): liest Titel, Künstler, Genre, BPM usw. für Rekordbox.
"""
import hashlib
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

import mutagen
from mutagen import id3
from mutagen.aiff import AIFF

BACKUP_DIR = Path.home() / "Music" / "FLAC-Originale"
CONVERTIBLE_SUFFIXES = {".flac"}              # wird zu AIFF (WAV läuft schon auf alten CDJs)
SUPPORTED_BIT_DEPTHS = {16, 24}               # mehr können alte CDJs nicht
MAX_LENGTH_DIFFERENCE_S = 1                   # to_cdj_aiff: erlaubte Rundungsdifferenz der Länge

# Vorbis-Kommentar (FLAC) -> ID3-Frame (AIFF)
VORBIS_TO_ID3 = {
    "title": id3.TIT2, "artist": id3.TPE1, "album": id3.TALB, "albumartist": id3.TPE2,
    "genre": id3.TCON, "bpm": id3.TBPM, "key": id3.TKEY, "initialkey": id3.TKEY,
    "date": id3.TDRC, "isrc": id3.TSRC, "label": id3.TPUB, "organization": id3.TPUB,
    "tracknumber": id3.TRCK, "composer": id3.TCOM, "remixer": id3.TPE4,
}
# ID3-Frame -> gemeinsamer Name für read_tags
ID3_TO_NAME = {"TIT2": "title", "TPE1": "artist", "TALB": "album", "TCON": "genre", "TBPM": "bpm",
               "TDRC": "date", "TSRC": "isrc", "TPUB": "label", "TRCK": "tracknumber"}


@dataclass(frozen=True)
class TrackTags:
    title: str
    artist: str = ""
    album: str = ""
    genre: str = ""
    label: str = ""
    isrc: str = ""
    bpm: float = 0.0
    year: int = 0
    track_no: int = 0
    length_s: int = 0
    sample_rate: int = 0
    bit_depth: int = 0
    bit_rate: int = 0


# ==========================================
# TAGS LESEN
# ==========================================
def first_number(text: str) -> float:
    """Erste Zahl aus Texten wie '128', '127,98', '2026-01-23' oder '3/12'; sonst 0."""
    digits = ""
    for char in text.strip():
        if char.isdigit():
            digits += char
        elif char in ".," and digits and "." not in digits:
            digits += "."
        elif digits:
            break
    try:
        return float(digits.rstrip("."))
    except ValueError:
        return 0.0


def raw_tags(audio) -> dict[str, str]:
    """Tags als {gemeinsamer Name: Text}, egal ob Vorbis (FLAC) oder ID3 (AIFF, WAV, MP3)."""
    if audio is None or audio.tags is None:
        return {}
    if isinstance(audio.tags, id3.ID3):
        return {name: str(audio.tags[frame].text[0]) for frame, name in ID3_TO_NAME.items()
                if frame in audio.tags and audio.tags[frame].text}
    tags: dict[str, str] = {}
    for key, values in audio.tags.items():
        name = "label" if key.lower() == "organization" else key.lower()
        if values and name not in tags:
            tags[name] = str(values[0])
    return tags


def read_tags(path: Path) -> TrackTags:
    """Liest die Infos, die Rekordbox beim Import braucht. Fehlender Titel -> Dateiname."""
    audio = mutagen.File(path)
    tags = raw_tags(audio)
    info = audio.info if audio is not None else None
    bit_depth = getattr(info, "bits_per_sample", 0) or 0
    sample_rate = getattr(info, "sample_rate", 0) or 0
    channels = getattr(info, "channels", 2) or 2
    # Unkomprimiert: aus den Eckdaten berechnet (wie Rekordbox), sonst die Bitrate der Datei
    bit_rate = sample_rate * bit_depth * channels // 1000 if bit_depth else (getattr(info, "bitrate", 0) or 0) // 1000
    return TrackTags(
        title=tags.get("title", "").strip() or path.stem,
        artist=tags.get("artist", "").strip(),
        album=tags.get("album", "").strip(),
        genre=tags.get("genre", "").strip(),
        label=tags.get("label", "").strip(),
        isrc=tags.get("isrc", "").strip(),
        bpm=first_number(tags.get("bpm", "")),
        year=int(first_number(tags.get("date", ""))),
        track_no=int(first_number(tags.get("tracknumber", ""))),
        length_s=round(getattr(info, "length", 0) or 0),
        sample_rate=sample_rate,
        bit_depth=bit_depth,
        bit_rate=bit_rate,
    )


# ==========================================
# UMWANDELN
# ==========================================
def run_afconvert(*args: str) -> None:
    """Führt afconvert aus. Wirft RuntimeError mit dessen Fehlertext."""
    result = subprocess.run(["afconvert", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"afconvert Code {result.returncode}")


def pcm_md5(path: Path, bit_depth: int) -> str:
    """Prüfsumme der dekodierten Samples (über eine temporäre WAV) – gleich bei gleichem Audio."""
    with tempfile.TemporaryDirectory() as tmp:
        decoded = Path(tmp) / "decoded.wav"
        run_afconvert("-f", "WAVE", "-d", f"LEI{bit_depth}", str(path), str(decoded))
        with wave.open(str(decoded), "rb") as file:
            return hashlib.md5(file.readframes(file.getnframes())).hexdigest()


def copy_tags(source: Path, target: Path) -> None:
    """Überträgt Tags und Cover in die AIFF: Vorbis-Kommentare (FLAC) oder ID3 (WAV, AIFF) unverändert."""
    audio = mutagen.File(source)
    aiff = AIFF(target)
    if aiff.tags is None:
        aiff.add_tags()
    if audio is not None and isinstance(audio.tags, id3.ID3):
        for frame in audio.tags.values():
            aiff.tags.add(frame)
    elif audio is not None and audio.tags is not None:
        for key, values in audio.tags.items():
            frame = VORBIS_TO_ID3.get(key.lower())
            if frame is not None and values:
                aiff.tags.add(frame(encoding=id3.Encoding.UTF8, text=list(values)))
        for picture in getattr(audio, "pictures", []):
            aiff.tags.add(id3.APIC(encoding=id3.Encoding.UTF8, mime=picture.mime, type=picture.type,
                                   desc=picture.desc, data=picture.data))
    aiff.save(v2_version=3)


def to_aiff(source: Path, bit_depth: int) -> Path:
    """Schreibt <name>.aiff neben die Quelle (über .part, nie halb fertig) und gibt den Pfad zurück.

    Eine vorhandene .aiff stammt aus einem abgebrochenen Lauf (sie wird erst nach der
    Prüfung umbenannt) und wird übernommen.
    """
    if bit_depth not in SUPPORTED_BIT_DEPTHS:
        raise RuntimeError(f"{bit_depth} Bit wird nicht unterstützt (nur 16 oder 24)")
    target = source.with_suffix(".aiff")
    if target.exists():
        return target
    part = target.with_name(target.name + ".part")
    run_afconvert("-f", "AIFF", "-d", f"BEI{bit_depth}", str(source), str(part))
    copy_tags(source, part)
    if pcm_md5(part, bit_depth) != pcm_md5(source, bit_depth):
        part.unlink()
        raise RuntimeError("Audio nach dem Umwandeln nicht identisch")
    part.rename(target)
    return target


def cdj_target_path(source: Path) -> Path:
    """<name>.aiff neben der Quelle; ist die Quelle selbst schon AIFF: <name> (CDJ).aiff."""
    if source.suffix.lower() in {".aif", ".aiff"}:
        return source.with_name(f"{source.stem} (CDJ).aiff")
    return source.with_suffix(".aiff")


def to_cdj_aiff(source: Path, bit_depth: int, sample_rate: int) -> Path:
    """Schreibt eine CDJ-taugliche AIFF (z. B. aus 32-Bit-Float-WAV) und gibt den Pfad zurück.

    Anders als to_aiff() ist das nicht bitgenau (Bit-Tiefe bzw. Samplerate ändern sich), daher wird
    geprüft, dass Format und Länge stimmen. Eine vorhandene Zieldatei wird nie überschrieben.
    """
    target = cdj_target_path(source)
    if target.exists():
        raise RuntimeError(f"'{target.name}' gibt es schon")
    part = target.with_name(target.name + ".part")
    try:
        run_afconvert("-f", "AIFF", "-d", f"BEI{bit_depth}@{sample_rate}", str(source), str(part))
        copy_tags(source, part)
        result, original = read_tags(part), read_tags(source)
        if (result.bit_depth, result.sample_rate) != (bit_depth, sample_rate) \
                or abs(result.length_s - original.length_s) > MAX_LENGTH_DIFFERENCE_S:
            raise RuntimeError("Umgewandelte Datei hat nicht das erwartete Format oder die falsche Länge")
    except Exception:
        part.unlink(missing_ok=True)
        raise
    part.rename(target)
    return target


def backup_path(original: Path) -> Path:
    """Ziel in BACKUP_DIR mit derselben Ordnerstruktur wie unterhalb des Home-Ordners."""
    home = Path.home()
    relative = original.relative_to(home) if original.is_relative_to(home) else original.relative_to("/")
    return BACKUP_DIR / relative


def move_to_backup(original: Path) -> Path:
    """Verschiebt das Original nach BACKUP_DIR und gibt das Ziel zurück."""
    target = backup_path(original)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(original, target)
    return target
