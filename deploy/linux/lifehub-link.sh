#!/usr/bin/env bash
# Lets Life Hub (in Docker on this machine) reach Argus, so its "Refresh all prices" and "Find cheaper options" work.
# Run once, as root:  sudo bash /opt/argus/deploy/linux/lifehub-link.sh
#
# What it does:
#   1. ufw: lets only Docker's networks (172.16.0.0/12) in on Argus's port; anything else from outside stays out.
#   2. argus.yaml: server.host 127.0.0.1 -> 0.0.0.0 (Argus already refuses that without its worker token).
#      Tailscale serve still reaches it on 127.0.0.1.
#   3. Life Hub's .env: ARGUS_URL=http://host.docker.internal:8600 and ARGUS_TOKEN (copied from Argus's .env on this
#      machine; the token is never printed).
#   4. Restarts argusd and Life Hub's app, then checks Life Hub can reach Argus.
# Backups of argus.yaml and Life Hub's .env are kept next to them (*.bak-<time>). Running it again changes nothing.
set -euo pipefail

ARGUS_DIR=${ARGUS_DIR:-/opt/argus}
LIFEHUB_DIR=${LIFEHUB_DIR:-/home/sas/apps/lifehub}
PORT=${PORT:-8600}
STAMP=$(date +%Y%m%d-%H%M%S)

[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }
[ -f "$ARGUS_DIR/argus.yaml" ] || { echo "No $ARGUS_DIR/argus.yaml"; exit 1; }
[ -f "$LIFEHUB_DIR/.env" ] || { echo "No $LIFEHUB_DIR/.env (set LIFEHUB_DIR)"; exit 1; }

token=$(grep -E '^ARGUS_WORKER_TOKEN=' "$ARGUS_DIR/.env" | tail -1 | cut -d= -f2- | tr -d '"'"'"' \r')
[ -n "$token" ] || { echo "No ARGUS_WORKER_TOKEN in $ARGUS_DIR/.env: Argus must have its token before it listens beyond this machine."; exit 1; }

# 1. ufw: Docker networks in, nothing else
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow from 172.16.0.0/12 to any port "$PORT" proto tcp comment 'Life Hub (Docker) to Argus' >/dev/null
  ufw deny "$PORT"/tcp comment 'Argus: nothing else from outside' >/dev/null
  echo "ufw: Docker networks may reach port $PORT; everything else from outside is refused."
else
  echo "ufw isn't active. Argus will listen on every card (its token still guards it). Stopping here: turn ufw on first."
  exit 1
fi

# 2. argus.yaml: listen beyond loopback
if grep -qE '^server:' "$ARGUS_DIR/argus.yaml" && awk '/^server:/{s=1;next} s&&/^[^ ]/{s=0} s&&/^  host: 127\.0\.0\.1/{f=1} END{exit !f}' "$ARGUS_DIR/argus.yaml"; then
  cp -p "$ARGUS_DIR/argus.yaml" "$ARGUS_DIR/argus.yaml.bak-$STAMP"
  awk '/^server:/{s=1;print;next} s&&/^[^ ]/{s=0} s&&/^  host: 127\.0\.0\.1/{sub(/127\.0\.0\.1/,"0.0.0.0")} {print}' \
    "$ARGUS_DIR/argus.yaml.bak-$STAMP" > "$ARGUS_DIR/argus.yaml"
  chown --reference="$ARGUS_DIR/argus.yaml.bak-$STAMP" "$ARGUS_DIR/argus.yaml"
  echo "argus.yaml: server.host is now 0.0.0.0 (backup argus.yaml.bak-$STAMP)."
else
  echo "argus.yaml: server.host isn't 127.0.0.1; left as it is."
fi

# 3. Life Hub's .env
env="$LIFEHUB_DIR/.env"
cp -p "$env" "$env.bak-$STAMP"
tmp=$(mktemp)
grep -vE '^(ARGUS_URL|ARGUS_TOKEN)=' "$env" > "$tmp" || true
printf 'ARGUS_URL=http://host.docker.internal:%s\nARGUS_TOKEN=%s\n' "$PORT" "$token" >> "$tmp"
cat "$tmp" > "$env"
rm -f "$tmp"
echo "Life Hub .env: ARGUS_URL and ARGUS_TOKEN set (backup .env.bak-$STAMP)."

# 4. Restart and check
systemctl restart argusd
for _ in $(seq 1 30); do curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break; sleep 1; done
owner=$(stat -c %U "$LIFEHUB_DIR")
sudo -u "$owner" docker compose -f "$LIFEHUB_DIR/docker-compose.yml" --project-directory "$LIFEHUB_DIR" up -d app >/dev/null
sleep 5
if docker exec lifehub-app-1 python -c "import urllib.request as u; u.urlopen('http://host.docker.internal:$PORT/health', timeout=5)" 2>/dev/null; then
  echo "Done: Life Hub reaches Argus. Try Refresh all prices on the price watch page."
else
  echo "Life Hub still can't reach Argus on host.docker.internal:$PORT. Check: sudo ufw status numbered; journalctl -u argusd -n 30"
  exit 1
fi
