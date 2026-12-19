"""Install tested GitHub Actions packages in an existing Tailor Hub cPanel app."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from getpass import getpass, GetPassWarning
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import warnings
from zipfile import BadZipFile, ZipFile

APP = Path(__file__).resolve().parent
STATE = APP / ".tailor-deploy"
RELEASES = STATE / "releases"
ACCESS = STATE / "access.json"
ACTIVE = STATE / "active.json"
PAUSE = STATE / "paused"
REPOSITORY = "yonathanmdev/tailor-hub"
REPOSITORY_ID = 1501808850
BRANCH = "main"
PACKAGE = "TailorHub-cPanel-MariaDB.zip"
LIMIT = 64 * 1024 * 1024
SHARED = (".cpanel-db.json", ".secret_key", ".cpanel-host", ".env")
ENTRYPOINTS = ("manage.py", "passenger_wsgi.py")


class DeployError(Exception):
    pass


def atomic_write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content)
    os.replace(temp.name, path)


def save(path, data):
    atomic_write(path, json.dumps(data, indent=2).encode())


def active():
    return json.loads(ACTIVE.read_text()) if ACTIVE.exists() else {}


class SecureRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise DeployError("GitHub returned a non-HTTPS redirect.")
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect:
            redirect.remove_header("Authorization")
        return redirect


class GitHub:
    def __init__(self, token):
        self.url = "https://api.github.com/repos/" + REPOSITORY
        self.token = token
        self.opener = urllib.request.build_opener(SecureRedirect())

    def get(self, path, *, binary=False):
        req = urllib.request.Request(self.url + path, headers={"Accept": "application/vnd.github+json"})
        # The artifact endpoint redirects to temporary storage on a different host.
        req.add_unredirected_header("Authorization", "Bearer " + self.token)
        try:
            with self.opener.open(req, timeout=60) as response:
                data = response.read(LIMIT + 1)
        except urllib.error.HTTPError as error:
            raise DeployError(f"GitHub HTTP {error.code}. Check the repository, Actions access and token.") from None
        except (OSError, urllib.error.URLError):
            raise DeployError("Cannot reach GitHub over HTTPS. Check cPanel outbound connections.") from None
        if len(data) > LIMIT:
            raise DeployError("Unexpectedly large response from GitHub.")
        return data if binary else json.loads(data)

    def latest(self):
        runs = self.get(f"/actions/workflows/cpanel.yml/runs?event=push&branch={BRANCH}&per_page=1")["workflow_runs"]
        if not runs:
            return None
        run = runs[0]
        if (run["event"] != "push" or run["head_branch"] != BRANCH
                or run["path"] != ".github/workflows/cpanel.yml"
                or run["repository"]["id"] != REPOSITORY_ID
                or (run["head_repository"] or {}).get("id") != REPOSITORY_ID
                or not re.fullmatch("[0-9a-f]{40}", run["head_sha"])):
            raise DeployError("Unexpected GitHub workflow identity.")
        if run["status"] != "completed" or run["conclusion"] != "success":
            return None
        return run

    def package(self, run):
        name = f"tailorhub-{run['head_sha']}-{run['run_attempt']}"
        records = self.get(f"/actions/runs/{run['id']}/artifacts?name={name}")["artifacts"]
        matches = [item for item in records if item["name"] == name]
        if not matches:
            return None  # A direct main push runs tests but doesn't publish.
        if len(matches) != 1 or matches[0]["expired"]:
            raise DeployError("Artifact expired or ambiguous. Re-run the successful merge workflow.")
        artifact = matches[0]
        data = self.get(f"/actions/artifacts/{int(artifact['id'])}/zip", binary=True)
        if "sha256:" + hashlib.sha256(data).hexdigest() != artifact.get("digest"):
            raise DeployError("GitHub artifact SHA-256 mismatch.")
        with ZipFile(BytesIO(data)) as archive:
            if archive.namelist() != [PACKAGE] or archive.getinfo(PACKAGE).file_size > LIMIT:
                raise DeployError("Invalid GitHub artifact layout.")
            return archive.read(PACKAGE)


def unpack(blob, folder):
    required = {*ENTRYPOINTS, "requirements.txt", "config/settings.py", "config/cpanel_mysql.py",
                "config/base_settings.py", "shops/models.py", "static/shops/style.css"}
    with ZipFile(BytesIO(blob)) as archive:
        names = set(archive.namelist())
        if not required <= names or len(names) != len(archive.infolist()):
            raise DeployError("Incomplete or duplicate release files.")
        if sum(entry.file_size for entry in archive.infolist()) > 3 * LIMIT:
            raise DeployError("Release exceeds the extraction limit.")
        for name in names:
            parts = name.split("/")
            if (any(not part or part.startswith(".") for part in parts) or "\\" in name
                    or parts[0] not in (*ENTRYPOINTS, "requirements.txt", "cpanel_setup.py",
                                        "config", "shops", "static", "wheels")
                    or name.endswith((".sqlite3", ".pem", ".thlicense", "customer_key.py"))):
                raise DeployError("Unexpected path in release ZIP.")
        archive.extractall(folder)
    for private in SHARED:
        (folder / private).symlink_to(APP / private)
    for optional in (".licenses", ".finance-ai", "config/customer_key.py"):
        if (APP / optional).exists():
            (folder / optional).symlink_to(APP / optional)


# The original app folder stays in place. Each Passenger worker and CLI process
# reads the same atomic pointer and keeps that release's imports for its lifetime.
LOADER = b'''# Tailor Hub auto-deploy loader
from pathlib import Path
import json, runpy, sys
state = Path(__file__).resolve().parent / ".tailor-deploy"
release = state / "releases" / json.loads((state / "active.json").read_text())["release"]
sys.path[:0] = [str(release), str(release / "_packages")]
'''


def loader(name):
    if name == "manage.py":
        return LOADER + b'runpy.run_path(str(release / "manage.py"), run_name="__main__")\n'
    return LOADER + b'application = runpy.run_path(str(release / "passenger_wsgi.py"))["application"]\n'


def restart():
    (APP / "tmp").mkdir(exist_ok=True)
    (APP / "tmp/restart.txt").touch()


def switch(target):
    for name in ENTRYPOINTS:
        original = STATE / ("original-" + name)
        if not original.exists():
            atomic_write(original, (APP / name).read_bytes())
    if target:
        save(ACTIVE, target)
        for name in ENTRYPOINTS:
            if (APP / name).read_bytes() != loader(name):
                atomic_write(APP / name, loader(name))
    else:
        for name in ENTRYPOINTS:
            atomic_write(APP / name, (STATE / ("original-" + name)).read_bytes())
        ACTIVE.unlink(missing_ok=True)
    restart()


def command(folder, *args, check=True):
    env = os.environ.copy()
    env.update(PYTHONPATH=str(folder / "_packages"), DJANGO_SETTINGS_MODULE="config.settings",
               DJANGO_DEBUG="0", DJANGO_HTTPS="1", TAILOR_HOST=(APP / ".cpanel-host").read_text().strip())
    return subprocess.run([sys.executable, *args], env=env, cwd=folder,
                          stdin=subprocess.DEVNULL, check=check, timeout=480)


def prepare(folder):
    command(folder, "-m", "pip", "install", "--disable-pip-version-check", "--no-index", "--no-cache-dir",
            "--find-links=wheels", "--target", str(folder / "_packages"), "-r", "requirements.txt",
            "PyMySQL==1.2.4", "--quiet")
    command(folder, "manage.py", "check", "--database", "default")


def migrate_and_check(folder):
    if command(folder, "manage.py", "migrate", "--check", "--noinput", check=False).returncode:
        # Export through the existing code before the schema changes.
        backup = STATE / ("before-" + folder.name + ".json.gz")
        command(APP, "manage.py", "dumpdata", "--all", "--output", str(backup))
        command(folder, "manage.py", "migrate", "--noinput")
    command(folder, "manage.py", "migrate", "--check", "--noinput")
    command(folder, "-c", """
from passenger_wsgi import application
from django.conf import settings
from django.test import Client
from django.db import connection
import os
if connection.vendor != 'mysql' or settings.DEBUG:
    raise SystemExit('Invalid production settings')
response = Client(HTTP_HOST=os.environ['TAILOR_HOST']).get('/login/', secure=True)
if response.status_code != 200:
    raise SystemExit('Login smoke check failed')
""")


def deploy(client):
    if PAUSE.exists():
        return "paused"
    old = active()
    run = client.latest()
    if not run:
        return "waiting for a successful main run"
    if run["head_sha"] == old.get("sha") or int(run["run_number"]) < old.get("number", 0):
        return "already current"
    blob = client.package(run)
    if blob is None:
        return "no merged PR artifact"
    stage = Path(tempfile.mkdtemp(prefix="release-", dir=RELEASES))
    try:
        unpack(blob, stage)
        prepare(stage)
        latest = client.latest()
        if not latest or (latest["id"], latest["run_attempt"]) != (run["id"], run["run_attempt"]):
            return "superseded"
        PAUSE.touch()  # An interrupted migration needs review before another attempt.
        migrate_and_check(stage)
        previous = {key: val for key, val in old.items() if key != "previous"}
        try:
            switch(dict(release=stage.name, sha=run["head_sha"], number=int(run["run_number"]), previous=previous))
        except Exception:
            switch(old)
            raise
        PAUSE.unlink()
        for path in RELEASES.glob("release-*"):
            if path.name not in (stage.name, old.get("release")) and path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
        return "deployed " + run["head_sha"]
    finally:
        if active().get("release") != stage.name:
            shutil.rmtree(stage, ignore_errors=True)


def setup():
    print(f"Connecting to {REPOSITORY} on {BRANCH}.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        token = getpass("GitHub token with Actions read access (hidden): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+", token):
        raise DeployError("Missing or invalid GitHub token.")
    client = GitHub(token)
    info = client.get("")
    if info["id"] != REPOSITORY_ID or info["default_branch"] != BRANCH:
        raise DeployError("Unexpected GitHub repository or default branch.")
    workflow = client.get("/actions/workflows/cpanel.yml")
    if workflow["state"] != "active" or workflow["path"] != ".github/workflows/cpanel.yml":
        raise DeployError("Enable the Tailor Hub cPanel workflow on GitHub.")
    save(ACCESS, {"token": token})
    print("Workflow found. Add this command to cPanel Cron Jobs:")
    print(shlex.join([sys.executable, str(APP / "auto_deploy.py"), "poll"]), ">>",
          shlex.quote(str(STATE / "deploy.log")), "2>&1")


@contextmanager
def lock():
    with (STATE / "lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DeployError("Another deployment is running.") from None
        yield


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("setup", "poll", "deploy", "status", "pause", "resume", "rollback"))
    action = parser.parse_args().action
    os.umask(0o077)
    if "public_html" in APP.parts or not all((APP / f).is_file() for f in (*SHARED[:3], *ENTRYPOINTS)):
        raise DeployError("Place auto_deploy.py in the private, configured Tailor Hub application folder.")
    STATE.mkdir(mode=0o700, exist_ok=True)
    RELEASES.mkdir(mode=0o700, exist_ok=True)
    with lock():
        if action == "setup":
            if sys.prefix == sys.base_prefix and not hasattr(sys, "real_prefix"):
                raise DeployError("Activate the cPanel Python environment first.")
            setup()
        elif action == "status":
            status = "paused" if PAUSE.exists() else "configured" if ACCESS.exists() else "not configured"
            print(status, active().get("sha", "original installation"))
            last = STATE / "last-poll"
            if last.exists():
                print("Last cron check:", last.read_text())
        elif action == "pause":
            PAUSE.touch()
        elif action == "resume":
            PAUSE.unlink(missing_ok=True)
        elif action == "rollback":
            current = active()
            if "previous" not in current:
                raise DeployError("No previous release.")
            PAUSE.touch()
            switch(current["previous"])
            print("Previous code restored, polling paused. Database unchanged.")
        else:
            if not ACCESS.exists():
                raise DeployError("Run python auto_deploy.py setup first.")
            result = deploy(GitHub(**json.loads(ACCESS.read_text())))
            if action == "poll":
                timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                atomic_write(STATE / "last-poll", f"{timestamp} {result}".encode())
            if action != "poll" or result.startswith("deployed "):
                print(result)


if __name__ == "__main__":
    try:
        main()
    except (DeployError, BadZipFile, GetPassWarning, OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Deployment stopped: {error}")
