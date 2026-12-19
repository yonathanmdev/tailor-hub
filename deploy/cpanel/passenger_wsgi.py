"""Passenger startup file for the hosted Tailor Hub package."""
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
os.umask(0o077)

# CloudLinux Python Selector starts its own interpreter. For cPanel's native
# Application Manager, use the virtual environment created in the app folder.
venv = root / ".venv"
if (venv / "bin/python").is_file() and Path(sys.prefix).resolve() != venv:
    python = str(venv / "bin/python")
    os.execl(python, python, *sys.argv)

host_file = root / ".cpanel-host"
if not host_file.is_file():
    raise RuntimeError("Run python cpanel_setup.py in the application directory first.")
os.environ["TAILOR_HOST"] = host_file.read_text(encoding="ascii").strip()
if os.environ["TAILOR_HOST"] == "tailorhub.ltbdev.com":
    # The original installation keeps its host file across releases.
    os.environ["TAILOR_HOST"] = "mekes.ltbdev.com"
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
os.environ["DJANGO_DEBUG"] = "0"
os.environ["DJANGO_HTTPS"] = "1"

from config.wsgi import application

# The release endpoint is only available in the managed cPanel installation.
if root.parent.name == "releases" and root.parent.parent.name == ".tailor-deploy":
    from django.urls import path
    from config.urls import urlpatterns
    from config.release_hook import release
    urlpatterns.insert(0, path("_deploy/", release))
