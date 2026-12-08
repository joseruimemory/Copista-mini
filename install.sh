#!/bin/sh
# Installs Copista mini for the current user: the app in ~/.local/share/copista-mini, and its entry in the
# applications menu (the launcher). Run it again to update. Nothing is installed system-wide.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
app="$data/copista-mini"
mkdir -p "$app" "$data/applications"
cp "$here/copista_mini.py" "$here/autocapture.py" "$here/emptymat.py" "$here/outline.py" "$here/pages.py" \
  "$here/book.py" "$here/awake.py" "$here/shutter.wav" "$here/copista-mini.svg" "$app/"
escaped=$(printf '%s' "$app" | sed 's/[\\&|]/\\&/g')  # the path, safe inside sed's replacement
sed "s|@APPDIR@|$escaped|g" "$here/copista-mini.desktop" > "$data/applications/copista-mini.desktop"
echo "Copista mini installed in $app"
echo "Launcher entry: $data/applications/copista-mini.desktop"
