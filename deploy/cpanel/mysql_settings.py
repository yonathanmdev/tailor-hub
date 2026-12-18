"""Settings for the cPanel MySQL distribution, for both Passenger and manage.py."""
from .base_settings import *  # noqa: F403
from .cpanel_mysql import database_settings

DATABASES = {"default": database_settings()}
