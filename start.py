"""Create the virtual environment, install offline, and start Tailor Hub."""

import argparse
from getpass import getpass
import ipaddress
import os
from pathlib import Path
import subprocess
import sys
import venv


def gmail_application():
    """Waitress calls this only for --gmail. Keep the prompt values in memory."""
    sender = input("Gmail address to send codes from: ").strip()
    if sender.count("@") != 1 or not all(sender.split("@")) or any(c.isspace() for c in sender):
        raise SystemExit("Enter a complete Gmail address and try again.")
    password = "".join(getpass("Gmail App Password (hidden): ").split())
    if len(password) != 16:
        raise SystemExit("Enter the 16-character App Password generated in your Google Account.")
    from config.wsgi import application
    from django.conf import settings

    settings.EMAIL_HOST = "smtp.gmail.com"
    settings.EMAIL_PORT = 465
    settings.EMAIL_USE_SSL = True
    settings.EMAIL_USE_TLS = False
    settings.DEFAULT_FROM_EMAIL = settings.EMAIL_HOST_USER = sender
    settings.EMAIL_HOST_PASSWORD = password
    return application


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="Install and migrate, then exit.")
    parser.add_argument("--gmail", action="store_true", help="Override .env for this run with a Gmail sender and App Password.")
    parser.add_argument("--lan", type=ipaddress.IPv4Address, help="Computer's private Wi-Fi IPv4 address.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.gmail and args.setup:
        parser.error("Use --gmail when starting the server without --setup.")
    if args.lan and (not args.lan.is_private or args.lan.is_unspecified or args.lan.is_reserved):
        parser.error("Use the computer's private IPv4 address, e.g. 192.168.1.20.")
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    if sys.version_info < (3, 11):
        parser.error("Please use Python 3.11 or newer.")

    os.chdir(Path(__file__).resolve().parent)
    if os.name != "nt":
        os.umask(0o077)
    # Don't pass obsolete credentials to venv, pip, migrations or Waitress.
    for name in list(os.environ):
        if name.startswith("TAILOR_EMAIL_") or name in ("SMS_API_KEY", "SMS_API_URL"):
            del os.environ[name]
    python = Path(".venv") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Creating .venv …", flush=True)
        venv.create(".venv", with_pip=True)

    subprocess.run([
        python, "-m", "pip", "install", "--no-index", "--find-links", "wheels",
        "--disable-pip-version-check", "--no-cache-dir", "--quiet", "-r", "requirements.txt",
    ], check=True)
    subprocess.run([python, "manage.py", "migrate", "--noinput", "--verbosity", "0"], check=True)
    if args.setup:
        print("Tailor Hub is ready.")
        return

    host = str(args.lan or "127.0.0.1")
    if args.lan:
        # Only listen on the selected interface. This opt-in mode is plain HTTP.
        os.environ["TAILOR_HOST"] = host
        print("Use this address only on a trusted private network. HTTP is not encrypted.")
    application = ["--call", "start:gmail_application"] if args.gmail else ["config.wsgi:application"]
    print(f"Open http://{host}:{args.port}/  |  Stop with Ctrl+C", flush=True)
    subprocess.run([
        python, "-m", "waitress", f"--listen={host}:{args.port}",
        "--max-request-body-size=1048576", *application,
    ], check=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
