"""Private database setup for the cPanel MariaDB and MySQL package."""
from getpass import GetPassWarning, getpass
import json
from pathlib import Path
import re
import sys
import warnings

import pymysql


SETTINGS_FILE = Path(__file__).resolve().parent.parent / ".cpanel-db.json"


def server_family(version):
    mariadb = "mariadb" in version.lower()
    if mariadb:
        version = version.removeprefix("5.5.5-")
    numbers = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    minimum = (10, 5, 0) if mariadb else (8, 0, 16)
    if not numbers or tuple(map(int, numbers.groups())) < minimum:
        sys.exit("Use MariaDB 10.5+ or MySQL 8.0.16+.")
    return "MariaDB" if mariadb else "MySQL"


def connection_options(host):
    options = {
        "charset": "utf8mb4",
        "connect_timeout": 10,
        "init_command": "SET SESSION sql_mode = CONCAT_WS(',', NULLIF(@@sql_mode, ''), 'STRICT_TRANS_TABLES')",
    }
    if host not in ("localhost", "127.0.0.1", "::1") and not host.startswith("/"):
        options.update(ssl_verify_cert=True, ssl_verify_identity=True)
    return options


def database_settings():
    pymysql.install_as_MySQLdb()
    if not SETTINGS_FILE.is_file():
        raise RuntimeError("Missing database settings. Run python cpanel_setup.py first.")
    data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    return {
        "ENGINE": "django.db.backends.mysql",
        "NAME": data["name"], "USER": data["user"], "PASSWORD": data["password"].encode("utf-8"),
        "HOST": data["host"], "OPTIONS": connection_options(data["host"]),
    }


def prompt():
    name = input("Database name (include cPanel prefix): ").strip()
    user = input("Database username (include cPanel prefix): ").strip()
    if not name or not user:
        sys.exit("Enter both full names from cPanel Database Wizard.")
    if user.lower().startswith("cpses_") or "@" in user:
        sys.exit("Use the permanent username from Database Wizard, without @localhost.")
    host = input("Database host [localhost] (press Enter for default): ").strip() or "localhost"
    if host == "localhost":
        for socket in ("/var/lib/mysql/mysql.sock", "/var/run/mysqld/mysqld.sock", "/var/run/mysql/mysql.sock"):
            try:
                if Path(socket).is_socket():
                    host = socket
                    break
            except PermissionError:
                continue
    if not host.startswith("/") and host != "::1" and not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        sys.exit("Use a database hostname without a URL or port, or a full local socket path.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            password = getpass("Database password (hidden): ")
        except GetPassWarning:
            sys.exit("Use the interactive cPanel Terminal so the password stays hidden.")
    if not password:
        sys.exit("Enter the password for the new database user.")
    return {"name": name, "user": user, "host": host, "password": password}


def configure():
    existing = SETTINGS_FILE.exists()
    data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8")) if existing else prompt()
    host = data["host"]
    options = connection_options(host)
    options["unix_socket" if host.startswith("/") else "host"] = host
    try:
        with pymysql.connect(database=data["name"], user=data["user"],
                             password=data["password"].encode("utf-8"), **options) as db:
            with db.cursor() as cursor:
                cursor.execute("SELECT VERSION(), @@character_set_database, @@default_storage_engine")
                version, charset, engine = cursor.fetchone()
                server = server_family(version)
                if engine.lower() != "innodb":
                    sys.exit("Ask the host for InnoDB as the default storage engine.")
                cursor.execute("SHOW TABLES")
                tables = {row[0] for row in cursor.fetchall()}
                if tables and (not existing or "django_migrations" not in tables):
                    sys.exit("Database is not empty. Create a new, empty database in Database Wizard.")
                if charset != "utf8mb4":
                    if tables:
                        sys.exit("Ask the host to check this database's character set before updating.")
                    cursor.execute("ALTER DATABASE CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    except pymysql.MySQLError as error:
        code = error.args[0] if error.args else None
        message = {
            1044: "Add the database user to this database with ALL PRIVILEGES.",
            1045: "Check the full database username and its database password.",
            1049: "Check the full database name, including the cPanel prefix.",
            2003: "Confirm the database host or socket with your hosting provider.",
            2026: "Ask the provider to verify the database TLS certificate and hostname.",
        }.get(code, "Confirm this database's permissions and server settings with your host.")
        sys.exit(f"Database error {code}. {message}")
    except RuntimeError as error:
        if "cryptography" in str(error):
            sys.exit('This MySQL login needs RSA support. Run python -m pip install "PyMySQL[rsa]==1.2.4" and retry.')
        raise
    if not existing:
        # cpanel_setup.py sets umask 077 before collecting credentials.
        with SETTINGS_FILE.open("x", encoding="utf-8") as output:
            json.dump(data, output)
    print(f"{server} connected. Preparing Tailor Hub tables.", flush=True)
