#!/usr/bin/env bash
# Developer setup on Linux or macOS: one Python 3.12 virtual environment per service.
# Run from the repository root:  bash scripts/setup.sh
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"

setup_service() {
  local dir="$root/$1" requirements="$2"
  [ -f "$dir/$requirements" ] || return 0
  echo "== $1"
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.12 "$dir/.venv" --allow-existing -q
    uv pip install --python "$dir/.venv/bin/python" -r "$dir/$requirements" -q
  else
    [ -x "$dir/.venv/bin/python" ] || python3.12 -m venv "$dir/.venv"
    "$dir/.venv/bin/python" -m pip install --quiet --upgrade pip
    "$dir/.venv/bin/python" -m pip install --quiet -r "$dir/$requirements"
  fi
}

setup_service gateway requirements-dev.txt
setup_service games/mystery requirements.txt
setup_service games/kitchen requirements.txt
setup_service games/quiz requirements.txt

if [ ! -f "$root/.env" ]; then
  # A new .env gets its own random secrets, so the system can start on the practice model with nothing typed in.
  # 32 random bytes each, written as hex so the database password is safe inside an address.
  new_secret() { python3 -c "import secrets; print(secrets.token_hex(32))"; }
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      JWT_SECRET=|INTERNAL_SECRET=|POSTGRES_PASSWORD=) echo "${line}$(new_secret)" ;;
      LLM_PROVIDER=) echo "LLM_PROVIDER=fake" ;;
      APP_BASE_URL=) echo "APP_BASE_URL=http://localhost:3100" ;;
      # A name with no value would replace the code's default with nothing and stop the service at start,
      # so every other empty name is written as a comment: remove the "# " and add a value to set it.
      [A-Z]*=) echo "# $line" ;;
      *) echo "$line" ;;
    esac
  done < "$root/.env.example" > "$root/.env"
  echo "Created .env from .env.example with new random secrets and LLM_PROVIDER=fake (the practice model)."
  echo "For the real model set LLM_PROVIDER=openai, OPENAI_API_KEY, OPENAI_MODEL and the two prices in .env."
fi
echo "Setup done."
