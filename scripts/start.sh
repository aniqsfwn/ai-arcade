#!/usr/bin/env bash
# Starts the whole arcade on Linux or macOS: the gateway, the three game services and the web app, each as a
# background process group with its output in var/logs/<name>.log. Process group ids go to var/arcade.pids.
# Run scripts/setup.sh once first. Run from anywhere:  bash scripts/start.sh [--no-browser]
# Stop everything it started with scripts/stop.sh.
root="$(cd "$(dirname "$0")/.." && pwd)"
logs="$root/var/logs"
pid_file="$root/var/arcade.pids"
open_browser=1
[ "${1:-}" = "--no-browser" ] && open_browser=0

services="gateway:gateway:8300 mystery:games/mystery:8301 kitchen:games/kitchen:8302 quiz:games/quiz:8303"

[ -f "$root/.env" ] || { echo "No .env file. Run scripts/setup.sh first."; exit 1; }
for entry in $services; do
  name="${entry%%:*}"; rest="${entry#*:}"; dir="${rest%%:*}"
  [ -x "$root/$dir/.venv/bin/python" ] || { echo "No virtual environment for $name. Run scripts/setup.sh first."; exit 1; }
done
[ -f "$pid_file" ] && { echo "var/arcade.pids exists: the arcade may already be running. Run scripts/stop.sh first."; exit 1; }

port_in_use() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
for port in 8300 8301 8302 8303 3100; do
  if port_in_use "$port"; then echo "Port $port is already in use. Stop whatever uses it, then try again."; exit 1; fi
done

mkdir -p "$logs"
: > "$pid_file"
set -m   # job control: every background job gets its own process group, so one kill reaches its children
started=""   # "name:pid" pairs

start_part() {   # name, directory, command...
  local name="$1" dir="$2"; shift 2
  (cd "$dir" && exec "$@") > "$logs/$name.log" 2>&1 &
  echo "$!" >> "$pid_file"
  started="$started $name:$!"
}

stop_started() {
  for pair in $started; do kill -TERM "-${pair#*:}" 2>/dev/null; done
  rm -f "$pid_file"
}

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo "Docker is running. PostgreSQL, Redis and the mailbox come from: docker compose up -d postgres redis mailpit"
fi

for entry in $services; do
  name="${entry%%:*}"; rest="${entry#*:}"; dir="${rest%%:*}"; port="${rest##*:}"
  start_part "$name" "$root/$dir" "$root/$dir/.venv/bin/python" -m app
  echo "Started $name on port $port."
done

# The built web server does not read .env, so pass on the NUXT_ settings that have a value.
while IFS= read -r line; do
  line="${line%$'\r'}"
  case "$line" in NUXT_*=?*) key="${line%%=*}"; value="${line#*=}"; value="${value%\"}"; value="${value#\"}"; export "$key=$value" ;; esac
done < "$root/.env"
if [ -f "$root/web/.output/server/index.mjs" ]; then
  PORT=3100 HOST=127.0.0.1 start_part web "$root/web" node .output/server/index.mjs
  page_url="http://localhost:3100"
  echo "Started web on port 3100 (built server, web/.output)."
else
  start_part web "$root/web" npm run dev
  page_url="http://localhost:3100"
  echo "Started web on port 3100 (npm run dev; there is no build in web/.output)."
fi

echo "Waiting up to 60 seconds for the gateway and the page..."
gateway_up=0; page_up=0; dead=""
for _ in $(seq 1 60); do
  [ "$gateway_up" = 1 ] || { curl -fs -m 3 http://127.0.0.1:8300/api/health >/dev/null 2>&1 && gateway_up=1; }
  [ "$page_up" = 1 ] || { curl -s -m 3 -o /dev/null "$page_url" && page_up=1; }
  for pair in $started; do kill -0 "${pair#*:}" 2>/dev/null || dead="$dead ${pair%%:*}"; done
  [ -n "$dead" ] && break
  [ "$gateway_up" = 1 ] && [ "$page_up" = 1 ] && break
  sleep 1
done

failed="$dead"
[ "$gateway_up" = 1 ] || case " $failed " in *" gateway "*) ;; *) failed="$failed gateway" ;; esac
[ "$page_up" = 1 ] || case " $failed " in *" web "*) ;; *) failed="$failed web" ;; esac
if [ -n "${failed# }" ]; then
  echo "These parts did not come up:$failed"
  for name in $failed; do echo "--- $name.log"; tail -n 15 "$logs/$name.log"; done
  stop_started
  echo "Stopped everything this script started."
  exit 1
fi

echo "The arcade is running: $page_url"
echo "Logs are in var/logs. Stop it with: bash scripts/stop.sh"
if [ "$open_browser" = 1 ]; then
  if command -v xdg-open >/dev/null 2>&1; then xdg-open "$page_url" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then open "$page_url" || true; fi
fi
