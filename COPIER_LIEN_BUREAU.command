#!/bin/zsh
# Copie le lien public courant sur le Bureau (à double-cliquer après un redémarrage du Mac).
u=$(cat /tmp/helixia_public_url.txt 2>/dev/null)
if [ -z "$u" ]; then
  echo "Lien public indisponible pour le moment. Relance DEMARRER_LIEN_PUBLIC.command."
  exit 1
fi
printf '%s\n' "$u" > "$HOME/Desktop/HELIXIA-LIEN.txt"
cat > "$HOME/Desktop/HELIXIA-PUBLIC.webloc" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>URL</key><string>$u</string></dict></plist>
XML
echo "Lien mis à jour sur le Bureau : $u"
