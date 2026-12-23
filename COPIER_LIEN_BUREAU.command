#!/bin/zsh
# Écrit le lien permanent Helixia sur le Bureau (remplace les anciens liens temporaires).
u="https://helixia-app.onrender.com"
printf '%s\n' "$u" > "$HOME/Desktop/HELIXIA-LIEN.txt"
cat > "$HOME/Desktop/HELIXIA-PUBLIC.webloc" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>URL</key><string>$u</string></dict></plist>
XML
echo "Lien permanent mis à jour sur le Bureau : $u"
