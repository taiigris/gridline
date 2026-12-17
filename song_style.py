"""Stil eines Songs: offizieller Club-Track oder Edit (Mashup, Bootleg, Edit-Pack, inoffizieller Pop-Remix).

Edits sind im Set die Würze – ein bekannter Pop- oder 80er-Song als Tech-House-Edit passt mal, aber ein Set
besteht hauptsächlich aus Club-Tracks. Erkannt wird das am Titel, am Künstler und am Label:
offizielle Releases haben ein Label und heißen meist „Extended Mix“ / „Original Mix“.
"""
import re

# Eindeutige Edit-Zeichen: Mashup, Bootleg, „A x B“ / „A vs B“, Nummern aus Edit-Packs („027 - …“),
# Genre-Anhängsel aus Edit-Packs („… - AFRO“)
_MARKERS = re.compile(
    r"\b(mash ?up|bootleg|boot|flip|rework|blend|edit|remake|vs\.?)\b"
    r"|\s[x×]\s"
    r"|^\s*\d{1,3}\s*[-.]\s"
    r"|\s-\s(tech|afro|house|techno|latin|bass|fire)\s*$",
    re.IGNORECASE,
)
_ARTIST_MARKERS = re.compile(r"\s[x×]\s|\bvs\.?\b", re.IGNORECASE)
_REMIX = re.compile(r"\b(remix|mix|edit|version)\b", re.IGNORECASE)
_OFFICIAL = re.compile(r"\b(extended|original|club|radio|dub)\s+(mix|version)\b", re.IGNORECASE)


def _clean(text: str) -> str:
    return " ".join((text or "").replace("_", " ").split())


def is_edit(artist: str, title: str, label: str) -> bool:
    """True für Mashups, Bootlegs, Edit-Packs und Remixe ohne Label (inoffiziell)."""
    artist, title, label = _clean(artist), _clean(title), _clean(label)
    if label and _OFFICIAL.search(title):
        return False
    if _MARKERS.search(title) or _ARTIST_MARKERS.search(artist):
        return True
    return not label and bool(_REMIX.search(title))
