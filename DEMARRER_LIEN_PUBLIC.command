#!/bin/zsh
# Démarre l'application Helixia et son lien public (Cloudflare).
# À utiliser quand le lien ne répond plus (Mac redémarré, tunnel fermé, etc.).
cd "$(dirname "$0")" || exit 1

echo "=== Helixia : lien public ==="

if ! lsof -tiTCP:5001 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Démarrage de l'application locale..."
  nohup ./venv/bin/python -m flask --app app run --host 0.0.0.0 --port 5001 > /tmp/helixia_app.log 2>&1 &
  sleep 3
else
  echo "Application locale déjà active."
fi

chmod +x helixia_tunnel.sh
pkill -f "cloudflared tunnel --url http://127.0.0.1:5001" >/dev/null 2>&1 || true
./helixia_tunnel.sh
