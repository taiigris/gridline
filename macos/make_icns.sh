#!/bin/bash
# Baut macos/Resources/AppIcon.icns aus macos/Resources/AppIcon-1024.png (1024x1024, mit transparentem Rand).
#
#   ./macos/make_icns.sh
set -euo pipefail

RESOURCES="$(cd "$(dirname "$0")" && pwd)/Resources"
SOURCE="$RESOURCES/AppIcon-1024.png"
ICONSET="$(mktemp -d)/AppIcon.iconset"
trap 'rm -rf "$(dirname "$ICONSET")"' EXIT

[[ -f "$SOURCE" ]] || { echo "Fehlt: $SOURCE" >&2; exit 1; }
read -r WIDTH HEIGHT < <(sips -g pixelWidth -g pixelHeight "$SOURCE" | awk '/pixel/ {print $2}' | xargs)
[[ "$WIDTH" == 1024 && "$HEIGHT" == 1024 ]] || { echo "AppIcon-1024.png muss 1024x1024 sein (ist ${WIDTH}x${HEIGHT})" >&2; exit 1; }

mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
    sips -z "$size" "$size" "$SOURCE" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
    sips -z $((size * 2)) $((size * 2)) "$SOURCE" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$RESOURCES/AppIcon.icns"
echo "== Fertig: $RESOURCES/AppIcon.icns"
