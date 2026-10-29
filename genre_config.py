"""Einstellungen für sort_rekordbox_playlist.py – hier darfst du frei anpassen."""

# Rekordbox-Ordner und Quell-Wiedergabeliste
FOLDER_NAME = "Tracks"
PLAYLIST_NAME = "All"

# Unterordner in "Tracks" für deine Sets (move_sets_to_tracks.py) und die Set-Wiedergabelisten
# (auch Quelle für copy_cues_from_streams.py)
SETS_FOLDER_NAME = "Sets"
SET_PLAYLISTS = [
    "UNBOUND",
    "HOLLER MODE",
    "FULL FORCE",
    "AFRO HOUSE - TECH HOUSE",
    "Kokoschinski #1",
    "Kokoschinski #2",
    "Kokoschinski BACKUP",
    "TM Sommerfest 2026",
    "Ibiza House Set",
]

# Feste Zuordnung Beatport-Stream -> eigene Datei (für replace_streams_in_sets.py), wenn du die
# Stream-Version nicht gekauft hast, aber eine andere Version davon spielen willst.
# Schlüssel: Beatport-ID aus dem Stream-Pfad /v4/catalog/tracks/<ID>/, Wert: Dateiname deiner Datei.
# Cues werden dabei NICHT übertragen (andere Version = andere Positionen).
MANUAL_STREAM_REPLACEMENTS = {
    "29724669": "01. Sean Paul, Odd Mob - Get Busy (Odd Mob Extended Club Mix).flac",
    "14988561": "01. Shouse - Love Tonight (Robin Schulz Extended Remix).flac",
    "21855760": "01. Empire Of The Sun, BLONDISH - Walking On A Dream (BLONDISH Extended Remix).flac",
    "19908674": "01. VA - I Adore You (Extended Mix).flac",
    "24381667": "Earth, Wind & Fire - September (KIDNXTDOOR Afro House Remix).wav",
    "24382901": "01. Sisco Kennedy - Disco Lines & Tinashe - No Broke Boys (Sisco Kennedy Belive Edit (Clean)).flac",
    # Andere Songs mit gleichem Titel – nur aktivieren, wenn du sie wirklich statt des Originals willst:
    # "28310150": "01. Eli Brown - Be The One (Extended Mix).flac",          # statt Adam Port, Keinemusik
    # "16891022": "01. Felipe Allenn, MORENITA - Morenita (Extended Mix).flac",  # statt Matroda, HUGEL
}

# Name für Songs ohne Genre
UNKNOWN_GENRE = "Unbekanntes Genre"

# Hauptgenre -> Rekordbox-Genres, die darin zusammengefasst werden (Groß-/Kleinschreibung egal).
# Genres, die hier nicht stehen, bekommen ein eigenes Hauptgenre.
# Ein Genre in eine eigene Zeile verschieben = eigene Wiedergabeliste.
GENRE_GROUPS = {
    # House
    "House": ["House", "Club-House", "Acid", "Minimal House"],  # Acid, Minimal House = Beatport-Sub-Genres von House
    "Deep House": ["Deep House"],
    "Progressive House": ["Progressive House"],
    "Future House": ["Future House"],
    "Funky / Disco House": ["Funky House", "Disco House", "Nu Disco / Disco"],
    "Latin House": ["Latin House", "Latino House"],
    "Bass House": ["Bass House"],
    "Electro House": ["Electro House"],
    "Tech House": ["Tech House", "Latin Tech"],
    "Minimal / Deep Tech": ["Minimal / Deep Tech", "Deep Tech"],
    "Afro House": ["Afro House", "Afro", "Afro / Latin", "Afro Melodic", "Afrohouse/Afrotech", "Afro Pop"],
    "Indie Tech": ["Indie Tech"],
    "Indie Dance": ["Indie Dance"],
    # EDM
    "Mainstage": ["Mainstage", "House / EDM", "Future Rave"],
    "Big Room": ["Big Room"],
    "Dance / Pop": ["Dance / Pop", "Dance", "Pop", "Рор"],  # "Рор" = kyrillisch geschriebenes "Pop"
    # Melodic / Techno
    "Melodic House & Techno": ["Melodic House & Techno", "Melodic House", "Melodic Techno"],
    "Electronica": ["Electronica"],
    "Techno": ["Techno", "Techno (Peak Time / Driving)", "Peak Time"],
    # Hard
    "Hard Techno": ["Hard Techno"],
    "Hard Dance": ["Hard Dance / Hardcore / Neo Rave", "Neo Rave", "Hardstyle"],
    # Trance
    "Trance": ["Trance (Main Floor)", "Vocal Trance", "Hard Trance"],
    "Psytrance": ["Psy-Trance"],
    # Bass
    "DnB": ["Drum & Bass"],
    "Dubstep": ["Dubstep"],
    "Trap": ["Trap"],
    # Rest
    "DJ Tools": ["DJ Tools / Acapellas", "DJ Edits", "Acapella", "Acapellas"],
    "Sonstiges": ["Music", "Rock", "Hip-Hop", "R&B"],
}

# Ab so vielen Songs bekommt ein Hauptgenre einen Ordner mit BPM-Wiedergabelisten.
# Kleinere Hauptgenres bleiben eine einzelne Wiedergabeliste.
# Ohne BPM-Ordner (alles flach): auf 100000 setzen.
MIN_SONGS_FOR_BPM_SPLIT = 20

# Name der Wiedergabeliste mit allen Songs eines Hauptgenres (im Genre-Ordner)
ALL_IN_GENRE_NAME = "Alle"

# BPM-Bereiche: (Name, von, bis) – jeweils inklusive
BPM_RANGES = [
    ("bis 119 BPM", 1, 119),
    ("120-123 BPM", 120, 123),
    ("124-126 BPM", 124, 126),
    ("127-129 BPM", 127, 129),
    ("130-134 BPM", 130, 134),
    ("135-144 BPM", 135, 144),
    ("145-159 BPM", 145, 159),
    ("160+ BPM", 160, 999),
]
UNKNOWN_BPM = "BPM unbekannt"

# BPM-Wiedergabelisten erst ab so vielen Songs anlegen (Rest ist trotzdem in "Alle")
MIN_SONGS_PER_BPM_PLAYLIST = 3

# Wiedergabeliste mit den Songs, die das Skript neu einsortiert hat (zusätzlich zu Genre/BPM).
# Es wird nie automatisch etwas entfernt; leeren mit: python sort_rekordbox_playlist.py --neu-leeren
NEW_PLAYLIST_NAME = "Neu"
