#!/bin/zsh
# Tunnel public Helixia via Cloudflare (HTTP/2, plus fiable que localtunnel).
# Écrit l'URL courante dans /tmp/helixia_public_url.txt et tente de mettre à jour le Bureau.
LOG=/tmp/helixia_cf.log
: > "$LOG"
/opt/homebrew/bin/cloudflared tunnel --url http://127.0.0.1:5001 --protocol http2 --no-autoupdate > "$LOG" 2>&1 &
pid=$!
url=""
for i in {1..90}; do
  url=$(grep -aoE 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' "$LOG" | tail -1)
  [ -n "$url" ] && break
  sleep 2
done
if [ -n "$url" ]; then
  printf '%s\n' "$url" > /tmp/helixia_public_url.txt
  # Le Bureau peut être protégé par macOS pour un LaunchAgent : on ignore l'erreur.
  {
    printf '%s\n' "$url" > "$HOME/Desktop/HELIXIA-LIEN.txt"
    cat > "$HOME/Desktop/HELIXIA-PUBLIC.webloc" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>URL</key><string>$url</string></dict></plist>
XML
  } >/dev/null 2>&1 || true
  echo "Helixia public : $url"
fi
wait $pid
