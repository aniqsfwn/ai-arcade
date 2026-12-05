#!/usr/bin/env bash
# Stops the arcade that scripts/start.sh started: exactly the process groups listed in var/arcade.pids, and then
# removes that file. It never stops any other process.
# Run from anywhere:  bash scripts/stop.sh
root="$(cd "$(dirname "$0")/.." && pwd)"
pid_file="$root/var/arcade.pids"

[ -f "$pid_file" ] || { echo "var/arcade.pids not found: nothing to stop."; exit 0; }
while IFS= read -r id; do
  case "$id" in ''|*[!0-9]*) continue ;; esac
  kill -TERM "-$id" 2>/dev/null || kill -TERM "$id" 2>/dev/null
  echo "Stopped process group $id (if it was still running)."
done < "$pid_file"
rm -f "$pid_file"
echo "Done. Containers, if any, keep running: docker compose down stops them."
