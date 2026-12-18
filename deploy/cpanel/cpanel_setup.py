"""Prepare a new installation in an activated cPanel virtual environment."""
import os
from pathlib import Path
import re
import subprocess
import sys


def check_sqlite():
    try:
        import sqlite3
    except ImportError:
        sys.exit("Ask the host for Python with SQLite support.")
    try:
        with sqlite3.connect(":memory:") as db:
            db.execute("SELECT json_valid('{}')")
    except sqlite3.Error as exc:
        sys.exit(f"Ask the host for Python with SQLite and JSON1 support: {exc}")
    if sqlite3.sqlite_version_info < (3, 31):
        sys.exit("Ask the host for SQLite 3.31 or newer for this Python version.")


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    os.umask(0o077)
    if "public_html" in root.parts or not (root / "manage.py").is_file():
        sys.exit("Extract the cPanel ZIP into a private app folder outside public_html.")
    if sys.prefix == sys.base_prefix and not hasattr(sys, "real_prefix"):
        sys.exit("Activate the Python application virtual environment first.")
    if not (3, 11) <= sys.version_info[:2] <= (3, 14):
        sys.exit("Choose Python 3.11 through 3.14 in cPanel.")
    mysql = (root / "config/cpanel_mysql.py").is_file()
    if mysql:
        if (root / "db.sqlite3").exists():
            sys.exit("Existing SQLite database detected. Use a separate new application folder.")
        print("Tailor Hub | MariaDB / MySQL setup")
    else:
        if (root / ".cpanel-db.json").exists():
            sys.exit("Existing MySQL configuration detected. Use the MySQL package.")
        check_sqlite()

    host = input("Website domain only, e.g. app.example.com: ").strip().lower()
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(host) > 253 or not re.fullmatch(rf"{label}(?:\.{label})+", host):
        sys.exit("Enter a DNS hostname without https://, port, path, or wildcard.")
    if host == "example.com" or host.endswith(".example.com"):
        sys.exit("Use your own domain instead of the example.")
    host_file = root / ".cpanel-host"
    if host_file.exists() and host_file.read_text(encoding="ascii").strip() != host:
        sys.exit("This installation already uses a different hostname.")

    os.environ.update(TAILOR_HOST=host, DJANGO_HTTPS="1", DJANGO_DEBUG="0",
                      DJANGO_SETTINGS_MODULE="config.settings")

    def run(*arguments):
        subprocess.run([sys.executable, *arguments], check=True)

    packages = ["-r", "requirements.txt"]
    if mysql:
        packages.append("PyMySQL==1.2.4")
    run("-m", "pip", "install", "--no-index", "--find-links=wheels", *packages)
    if mysql:
        from config.cpanel_mysql import configure
        configure()
    run("manage.py", "check", "--database", "default")
    run("manage.py", "migrate", "--noinput")
    run("manage.py", "check", "--deploy")
    if not host_file.exists():
        host_file.write_text(host + "\n", encoding="ascii")
    print(f"Setup complete for https://{host}/")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
