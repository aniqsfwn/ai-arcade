"""AI Arcade player launcher.

Starts the gateway, the three games and the page on this computer only (127.0.0.1), opens the browser, and stops
everything when this window is closed. It needs nothing installed: the Python runtime, the services, their packages,
Node.js and the built pages are all inside the folder this file sits in.

    AI Arcade            start and play
    AI Arcade --setup    change the model key, the model name or the email settings

The player's own data lives outside the program folder, so an update keeps it:
    Windows  %LOCALAPPDATA%\\AIArcade
    Linux    $XDG_DATA_HOME/ai-arcade  (usually ~/.local/share/ai-arcade)
It holds settings.json (the model key and, if given, the email and its app password), the accounts and leaderboards
(arcade.db, SQLite), each game's saves, and the logs. Nothing in the program folder or the installer holds a key.

Rate-limit counters are kept in memory, which is correct here because there is exactly one gateway process.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

BUNDLE = Path(__file__).resolve().parent
APP = BUNDLE / "app"
IS_WINDOWS = os.name == "nt"
PYTHON = BUNDLE / "python" / ("python.exe" if IS_WINDOWS else "bin/python3")
NODE = BUNDLE / "node" / ("node.exe" if IS_WINDOWS else "bin/node")
PAGE = "http://localhost:3100"
PORTS = {"gateway": 8300, "mystery": 8301, "kitchen": 8302, "quiz": 8303, "web": 3100}
DEFAULTS_FILE = BUNDLE / "defaults.json"   # model name and prices suggested at first run; no secrets
MAIL_SERVERS = {"gmail.com": "smtp.gmail.com", "googlemail.com": "smtp.gmail.com", "outlook.com": "smtp-mail.outlook.com",
                "hotmail.com": "smtp-mail.outlook.com", "live.com": "smtp-mail.outlook.com",
                "yahoo.com": "smtp.mail.yahoo.com", "icloud.com": "smtp.mail.me.com"}


def data_dir() -> Path:
    if IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "AIArcade"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "ai-arcade"
    base.mkdir(parents=True, exist_ok=True)
    return base


DATA = data_dir()
SETTINGS = DATA / "settings.json"


def load_settings() -> dict:
    if SETTINGS.exists():
        try:
            return json.loads(SETTINGS.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {}


def save_settings(settings: dict) -> None:
    settings.setdefault("jwt_secret", secrets.token_hex(32))
    settings.setdefault("internal_secret", secrets.token_hex(32))
    SETTINGS.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    if not IS_WINDOWS:
        os.chmod(SETTINGS, 0o600)


def defaults() -> dict:
    try:
        return json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"openai_model": "", "price_input_per_m": "", "price_output_per_m": ""}


def test_key(key: str, model: str) -> tuple[bool, str]:
    """Ask the model provider whether this key may use this model. Nothing is stored."""
    if not key.strip():
        return False, "Type a key first."
    url = "https://api.openai.com/v1/models" + (f"/{model.strip()}" if model.strip() else "")
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key.strip()}"})
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            return (reply.status == 200), "The key works."
    except urllib.error.HTTPError as error:
        if error.code == 401:
            return False, "The provider refused this key."
        if error.code == 404:
            return False, "The key works, but this model name is not available to it."
        return False, f"The provider answered {error.code}."
    except OSError:
        return False, "Could not reach the provider. Check the internet connection."


def mail_server_for(email: str) -> str:
    return MAIL_SERVERS.get(email.strip().lower().rpartition("@")[2], "")


def setup_window(current: dict) -> dict | None:
    """The first-run pop-up. Returns the settings to save, or None when the player closed it."""
    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception:   # no window system: ask in the console instead
        return setup_console(current)

    base = defaults()
    result: dict | None = None
    root = tk.Tk()
    root.title("AI Arcade: first-time setup")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=16)
    frame.grid()
    row = 0

    def label(text: str, bold: bool = False) -> None:
        nonlocal row
        ttk.Label(frame, text=text, wraplength=460, justify="left",
                  font=("Segoe UI", 10, "bold") if bold else ("Segoe UI", 9)).grid(row=row, column=0, columnspan=3,
                                                                                    sticky="w", pady=(0, 6))
        row += 1

    def field(caption: str, value: str, show: str = "") -> "tk.StringVar":
        nonlocal row
        variable = tk.StringVar(value=value)
        ttk.Label(frame, text=caption).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=variable, width=44, show=show).grid(row=row, column=1, sticky="w", pady=3)
        row += 1
        return variable

    label("The games use an AI model from OpenAI. Paste your own API key here. It is saved only in your own "
          "settings file on this computer and is never sent anywhere except to the model provider.", bold=False)
    key = field("OpenAI API key (required)", current.get("openai_api_key", ""), show="*")
    model = field("Model name", current.get("openai_model") or base.get("openai_model", ""))
    status = tk.StringVar(value="")
    ttk.Label(frame, textvariable=status, wraplength=300).grid(row=row, column=1, sticky="w")

    def on_test() -> None:
        status.set("Testing...")
        root.update_idletasks()
        status.set(test_key(key.get(), model.get())[1])

    ttk.Button(frame, text="Test key", command=on_test).grid(row=row, column=0, sticky="w", pady=(0, 10))
    row += 1
    label("Optional: to make \"Forgot password\" work, give an email address and an app password for it. "
          "Leave both empty and the sign-in page will say \"Password reset is off\".")
    email = field("Email address (optional)", current.get("email", ""))
    app_password = field("Its app password (optional)", current.get("email_app_password", ""), show="*")
    server = field("Mail server (filled in for common providers)", current.get("smtp_host", ""))

    def finish(mode: str) -> None:
        nonlocal result
        if mode == "openai":
            if not key.get().strip():
                status.set("A key is required to play with the real model.")
                return
            if not model.get().strip():
                status.set("Type the model name.")
                return
        chosen = dict(current)
        chosen.update({"mode": mode, "openai_api_key": key.get().strip(), "openai_model": model.get().strip(),
                       "email": email.get().strip(), "email_app_password": app_password.get().strip(),
                       "smtp_host": server.get().strip() or mail_server_for(email.get()),
                       "price_input_per_m": current.get("price_input_per_m") or base.get("price_input_per_m", ""),
                       "price_output_per_m": current.get("price_output_per_m") or base.get("price_output_per_m", "")})
        result = chosen
        root.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=row, column=0, columnspan=3, sticky="e", pady=(12, 0))
    ttk.Button(buttons, text="Play on the practice model (no key)", command=lambda: finish("practice")).grid(row=0, column=0, padx=4)
    ttk.Button(buttons, text="Save and play", command=lambda: finish("openai")).grid(row=0, column=1, padx=4)
    root.mainloop()
    return result


def setup_console(current: dict) -> dict | None:
    base = defaults()
    print("\nFirst-time setup. Press Enter to keep the value shown in brackets.")
    key = input("OpenAI API key (leave empty to play on the practice model): ").strip() or current.get("openai_api_key", "")
    suggested = current.get("openai_model") or base.get("openai_model", "")
    model = input(f"Model name [{suggested}]: ").strip() or suggested
    if key:
        print(test_key(key, model)[1])
    email = input("Email address for Forgot password (optional): ").strip()
    app_password = input("Its app password (optional): ").strip() if email else ""
    chosen = dict(current)
    chosen.update({"mode": "openai" if key else "practice", "openai_api_key": key, "openai_model": model, "email": email,
                   "email_app_password": app_password, "smtp_host": mail_server_for(email),
                   "price_input_per_m": current.get("price_input_per_m") or base.get("price_input_per_m", ""),
                   "price_output_per_m": current.get("price_output_per_m") or base.get("price_output_per_m", "")})
    return chosen


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def environment(settings: dict) -> dict:
    """What every service is started with. Only this computer's address is ever used."""
    real = settings.get("mode") == "openai" and bool(settings.get("openai_api_key"))
    env = {name: value for name, value in os.environ.items()
           if name.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
                               "COMSPEC", "PATHEXT", "LANG", "LC_ALL", "XDG_DATA_HOME", "SYSTEMDRIVE", "PROGRAMDATA",
                               "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "USERNAME", "USER"}}
    logs = DATA / "logs"
    logs.mkdir(exist_ok=True)
    env.update({
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
        "JWT_SECRET": settings["jwt_secret"], "INTERNAL_SECRET": settings["internal_secret"],
        "DATABASE_URL": "sqlite:///" + (DATA / "arcade.db").as_posix(),
        "GATEWAY_HOST": "127.0.0.1", "GATEWAY_PORT": "8300", "GATEWAY_INTERNAL_URL": "http://127.0.0.1:8300",
        "ALLOWED_ORIGINS": "http://localhost:3100,http://127.0.0.1:3100", "APP_BASE_URL": PAGE,
        "MYSTERY_URL": "http://127.0.0.1:8301", "KITCHEN_URL": "http://127.0.0.1:8302", "QUIZ_URL": "http://127.0.0.1:8303",
        "MYSTERY_HOST": "127.0.0.1", "MYSTERY_PORT": "8301", "MYSTERY_DATA_DIR": str(DATA / "mystery"),
        "KITCHEN_HOST": "127.0.0.1", "KITCHEN_PORT": "8302", "KITCHEN_DATA_DIR": str(DATA / "kitchen"),
        "QUIZ_HOST": "127.0.0.1", "QUIZ_PORT": "8303", "QUIZ_DATA_DIR": str(DATA / "quiz"),
        "LOG_DIR": str(logs), "LOG_LEVEL": "INFO",
        "LLM_PROVIDER": "openai" if real else "fake", "QUIZ_AGENTS_LIVE": "true" if real else "false",
        "HOST": "127.0.0.1", "PORT": "3100", "NUXT_GATEWAY_URL": "http://127.0.0.1:8300",
    })
    if real:
        env["OPENAI_API_KEY"] = settings["openai_api_key"]
        env["OPENAI_MODEL"] = settings.get("openai_model", "")
        for name, key in (("PRICE_INPUT_PER_M", "price_input_per_m"), ("PRICE_OUTPUT_PER_M", "price_output_per_m")):
            if str(settings.get(key, "")).strip():
                env[name] = str(settings[key])
    if settings.get("email") and settings.get("email_app_password") and settings.get("smtp_host"):
        env.update({"SMTP_HOST": settings["smtp_host"], "SMTP_PORT": "587", "SMTP_STARTTLS": "true",
                    "SMTP_USER": settings["email"], "SMTP_PASSWORD": settings["email_app_password"],
                    "SMTP_FROM": f"AI Arcade <{settings['email']}>"})
    return env


def start_all(env: dict) -> list[tuple[str, subprocess.Popen]]:
    logs = DATA / "logs"
    services = [("gateway", APP / "gateway"), ("mystery", APP / "games" / "mystery"),
                ("kitchen", APP / "games" / "kitchen"), ("quiz", APP / "games" / "quiz")]
    started = []
    for name, folder in services:
        out = open(logs / f"{name}.out.log", "ab")
        command = [str(PYTHON), str(BUNDLE / "run_service.py"), str(BUNDLE / "site" / name), str(folder)]
        started.append((name, subprocess.Popen(command, cwd=str(folder), env=env, stdout=out, stderr=subprocess.STDOUT)))
    out = open(logs / "web.out.log", "ab")
    web = APP / "web"
    started.append(("web", subprocess.Popen([str(NODE), str(web / ".output" / "server" / "index.mjs")], cwd=str(web),
                                            env=env, stdout=out, stderr=subprocess.STDOUT)))
    return started


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as reply:
            return reply.status == 200
    except (urllib.error.URLError, OSError):
        return False


def wait_until_up(started: list[tuple[str, subprocess.Popen]], seconds: int = 180) -> str:
    checks = {"gateway": "http://127.0.0.1:8300/api/health", "mystery": "http://127.0.0.1:8301/health",
              "kitchen": "http://127.0.0.1:8302/health", "quiz": "http://127.0.0.1:8303/health",
              "web": "http://127.0.0.1:3100/api/health"}
    waiting = dict(checks)
    deadline = time.time() + seconds
    while waiting and time.time() < deadline:
        for name, process in started:
            if process.poll() is not None:
                return f"The {name} part stopped while starting. See {DATA / 'logs' / (name + '.out.log')}"
        for name in [n for n, url in waiting.items() if answers(url)]:
            print(f"  {name} is ready")
            del waiting[name]
        time.sleep(1)
    return "" if not waiting else "Still not ready after three minutes: " + ", ".join(waiting)


def stop_all(started: list[tuple[str, subprocess.Popen]]) -> None:
    for _name, process in started:
        if process.poll() is None:
            process.terminate()
    deadline = time.time() + 8
    for _name, process in started:
        try:
            process.wait(timeout=max(0.1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            process.kill()


def main() -> int:
    print("AI Arcade")
    settings = load_settings()
    if "--setup" in sys.argv or not settings.get("mode"):
        chosen = setup_window(settings)
        if chosen is None:
            print("Setup was closed; nothing was started.")
            return 1
        save_settings(chosen)
        settings = load_settings()
    if "jwt_secret" not in settings:
        save_settings(settings)
        settings = load_settings()

    busy = [f"{name} ({port})" for name, port in PORTS.items() if port_in_use(port)]
    if busy:
        print("These local ports are already in use, so AI Arcade may already be running: " + ", ".join(busy))
        if answers("http://127.0.0.1:3100/api/health"):
            webbrowser.open(PAGE)
        return 1

    for folder in ("mystery", "kitchen", "quiz", "logs"):
        (DATA / folder).mkdir(exist_ok=True)
    mode = "your OpenAI key" if settings.get("mode") == "openai" else "the practice model (no key)"
    print(f"Starting the games with {mode}. The first start takes about a minute...")
    started = start_all(environment(settings))
    try:
        problem = wait_until_up(started)
        if problem:
            print(problem)
            return 1
        if "--no-browser" not in sys.argv:
            webbrowser.open(PAGE)
        print(f"\nAI Arcade is running at {PAGE}")
        print("Keep this window open while you play. Close it (or press Ctrl+C) to stop the games.")
        if not settings.get("email"):
            print("Password reset is off (no email was given). Run \"AI Arcade --setup\" to add one.")
        while all(process.poll() is None for _name, process in started):
            time.sleep(1)
        stopped = [name for name, process in started if process.poll() is not None]
        print("A part stopped: " + ", ".join(stopped) + f". See the logs in {DATA / 'logs'}")
        return 1
    except KeyboardInterrupt:
        print("\nStopping...")
        return 0
    finally:
        stop_all(started)


if __name__ == "__main__":
    code = main()
    if code and "--no-pause" not in sys.argv:
        try:
            input("\nPress Enter to close this window.")
        except EOFError:
            pass
    raise SystemExit(code)
