#!/bin/sh
# Installs AI Arcade for this Linux user: copies the program to ~/.local/opt/ai-arcade and adds "AI Arcade" to the
# applications menu. Nothing else is installed and no root rights are needed. Your accounts, saves and settings live
# in ~/.local/share/ai-arcade and are kept when you install a newer version over this one.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
dest="$HOME/.local/opt/ai-arcade"
mkdir -p "$dest" "$HOME/.local/share/applications"
rm -rf "$dest"
cp -a "$here/AIArcade" "$dest"
chmod +x "$dest/ai-arcade.sh" "$dest/python/bin/"* "$dest/node/bin/node"
cat > "$HOME/.local/share/applications/ai-arcade.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=AI Arcade
Comment=Three AI games behind one sign-in
Exec=$dest/ai-arcade.sh
Terminal=true
Categories=Game;
DESKTOP
echo "Installed. Open \"AI Arcade\" from the applications menu, or run $dest/ai-arcade.sh"
echo "To remove it, delete $dest and ~/.local/share/applications/ai-arcade.desktop; your data stays in ~/.local/share/ai-arcade."
