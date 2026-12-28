<p align="center">
  <img src="docs/images/logo.png" alt="Gridline logo" width="128" height="128">
</p>

<h1 align="center">Gridline</h1>

<p align="center">
  <strong>Gets new tracks CDJ-ready in one click – and helps you build the set.</strong><br>
  FLAC ➔ AIFF, into Rekordbox, sorted by genre and BPM, analysis checked, hot cues set.
</p>

<p align="center">
  <img alt="macOS 14+" src="https://img.shields.io/badge/macOS-14%2B-black?logo=apple">
  <img alt="Apple Silicon" src="https://img.shields.io/badge/Apple%20Silicon-arm64-black">
  <img alt="Rekordbox 6/7" src="https://img.shields.io/badge/Rekordbox-6%20%2F%207-black">
  <img alt="Download" src="https://img.shields.io/github/v/release/taiigris/gridline?label=download">
</p>

<p align="center">
  <img src="docs/images/screenshot.png" alt="Gridline – main window" width="820">
</p>

## Library prep

One button – **Update Tracks** – imports new songs, converts FLAC to AIFF (cues kept), fixes broken files,
sorts everything into genre/BPM playlists, collects unanalysed songs, nudges misaligned beatgrids
onto the kick and sets hot cues (Intro, Drop, Break, Last Drop, Outro). Every step also runs on its own.

```
Tracks/
├── All · Neu (new) · Nicht analysiert (not analysed)
├── Afro House/   Alle · 120-123 BPM · 124-126 BPM …
├── Tech House/ …
└── Sets/
```

## Sets & profiles

<p align="center">
  <img src="docs/images/profile.png" alt="Gridline – sets and profiles" width="820">
</p>

Define your own folder structure with rules (genre, BPM, energy, key, rating, year, MyTags), or keep the
built-in Gridline profile.

## Set builder

<p align="center">
  <img src="docs/images/set-builder.png" alt="Gridline – set builder with energy curve" width="820">
</p>

Pick a curve (opening, peak time, closing, whole night) and a length. Gridline suggests songs that follow the
energy curve with harmonic (Camelot) and tempo-friendly transitions.

- **Preview** any song from its drop, scrub, jump ±8 bars or straight to its cues.
- **Auto-mix** two songs: the next track is tempo-matched (pitch kept) and started on the beat.
  Choose the transition per slot:
  - **In-Out** – B's intro starts exactly when A's outro begins
  - **Breakdown** – B comes in during A's breakdown; B's drop lands where A's would return
  - **Drop Switch** – A's build-up, then a hard cut to B's drop
- **Save in Gridline** first (<kbd>⌘</kbd> <kbd>S</kbd>), send to Rekordbox when you're happy.

## Safe by design

Backup of `master.db` before every change · dry-run mode · writes only while Rekordbox is closed ·
your own playlists are never touched · safe to run again.

## Install

1. Download the zip from [Releases](https://github.com/taiigris/gridline/releases/latest) and move
   `Gridline.app` to Applications.
2. First launch: right-click ➔ **Open** (unsigned app), or
   `xattr -dr com.apple.quarantine /Applications/Gridline.app`

Requires Apple Silicon, macOS 14+, Rekordbox 6 or 7. Python and all packages are bundled.
The app's interface is in German.

## Develop

```sh
./macos/build_app.sh                               # ➔ macos/build/Gridline.app
swift test --package-path macos                    # app tests
venv/bin/python -m unittest discover -s tests -t . # script tests
```

Needs Xcode command line tools and [`uv`](https://github.com/astral-sh/uv). Built on
[pyrekordbox](https://github.com/dylanljones/pyrekordbox) and [mutagen](https://github.com/quodlibet/mutagen).

---

<sub>Private project, not affiliated with AlphaTheta or Pioneer DJ. “rekordbox” is a trademark of AlphaTheta
Corporation. Use at your own risk – backups are made automatically, your own backup never hurts.</sub>
