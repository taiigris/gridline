#!/bin/bash
# Baut "Gridline.app" (Apple Silicon) mit eigener Python-Laufzeit – läuft ohne venv, Homebrew oder ffmpeg.
#
#   ./macos/build_app.sh              -> macos/build/Gridline.app
#
# Voraussetzungen zum Bauen (nicht zum Benutzen): Xcode bzw. Command Line Tools und uv (brew install uv).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MACOS="$ROOT/macos"
APP_NAME="Gridline"
BUNDLE_ID="local.gridline"
VERSION="1.2"
PYTHON_VERSION="3.14"
APP="$MACOS/build/$APP_NAME.app"
RESOURCES="$APP/Contents/Resources"

echo "== Swift-App bauen"
swift build --package-path "$MACOS" -c release --arch arm64
BIN_DIR="$(swift build --package-path "$MACOS" -c release --arch arm64 --show-bin-path)"

echo "== App-Bundle anlegen"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$RESOURCES/scripts" "$RESOURCES/defaults"
cp "$BIN_DIR/Gridline" "$APP/Contents/MacOS/Gridline"
cp "$MACOS/Resources/AppIcon.icns" "$RESOURCES/AppIcon.icns"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>$APP_NAME</string>
    <key>CFBundleDisplayName</key><string>$APP_NAME</string>
    <key>CFBundleIdentifier</key><string>$BUNDLE_ID</string>
    <key>CFBundleExecutable</key><string>Gridline</string>
    <key>CFBundleIconFile</key><string>AppIcon</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$VERSION</string>
    <key>CFBundleVersion</key><string>$VERSION</string>
    <key>LSMinimumSystemVersion</key><string>14.0</string>
    <key>LSApplicationCategoryType</key><string>public.app-category.music</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

echo "== Skripte kopieren (genre_config.py nur als Vorlage, die echte liegt in Application Support)"
for script in "$ROOT"/*.py; do
    if [[ "$(basename "$script")" == "genre_config.py" ]]; then
        cp "$script" "$RESOURCES/defaults/"
    else
        cp "$script" "$RESOURCES/scripts/"
    fi
done

echo "== Python $PYTHON_VERSION einbetten"
uv python install "$PYTHON_VERSION"
PYTHON_BIN="$(uv python find --managed-python "$PYTHON_VERSION")"
PYTHON_HOME="$(cd "$(dirname "$PYTHON_BIN")/.." && pwd -P)"
cp -R "$PYTHON_HOME" "$RESOURCES/python"
rm -f "$RESOURCES"/python/lib/python*/EXTERNALLY-MANAGED
uv pip install --python "$RESOURCES/python/bin/python3" --requirement "$ROOT/requirements.txt" --compile-bytecode
# Nicht benötigte Teile entfernen (kleiner, weniger zu signieren)
rm -rf "$RESOURCES"/python/lib/python*/{test,idlelib,tkinter,turtledemo,ensurepip} "$RESOURCES"/python/lib/{tcl,tk}* \
       "$RESOURCES"/python/include "$RESOURCES"/python/share

echo "== Selbsttest der eingebetteten Python-Laufzeit"
PYTHONDONTWRITEBYTECODE=1 "$RESOURCES/python/bin/python3" -I -c \
    "import sys; sys.path[:0] = ['$RESOURCES/scripts', '$RESOURCES/defaults']; import pyrekordbox, mutagen, audio_convert, import_tracks, profiles, sort_by_profile, library_snapshot, energy, set_builder, fix_beatgrid; print('ok', sys.version.split()[0])"

echo "== Signieren (ad hoc)"
find "$RESOURCES/python" -type f \( -name "*.so" -o -name "*.dylib" -o -perm -u+x \) -print0 |
    while IFS= read -r -d '' file; do
        if file -b "$file" | grep -q "Mach-O"; then
            codesign --force --sign - "$file" 2>&1 | { grep -v "replacing existing signature" || true; }
        fi
    done
codesign --force --sign - "$APP"
codesign --verify --strict "$APP"

echo "== Fertig: $APP ($(du -sh "$APP" | cut -f1))"
