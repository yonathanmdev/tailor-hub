"""Settings for the cPanel MySQL distribution, for both Passenger and manage.py."""
from .base_settings import *  # noqa: F403
from .cpanel_mysql import database_settings

DATABASES = {"default": database_settings()}

if BASE_DIR.parent.name == "releases" and BASE_DIR.parent.parent.name == ".tailor-deploy":
    HOSTED_QWEN = True
    FINANCE_AI_DIR = BASE_DIR.parents[2] / ".mekes-qwen"
