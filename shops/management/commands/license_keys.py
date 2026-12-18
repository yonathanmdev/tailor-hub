import os
from pathlib import Path

from Cryptodome.PublicKey import ECC
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from shops.issuer import public_value, read_signing_key
from shops.licensing import LicenseError


class Command(BaseCommand):
    help = "Create the issuer key once or restore its public verification module."

    def handle(self, **options):
        private = Path(settings.SIGNING_KEY_PATH)
        public = Path(settings.BASE_DIR) / "config" / "customer_key.py"
        try:
            if not private.exists():
                if public.exists():
                    raise CommandError("Public key already exists. Restore the matching private key from backup.")
                private.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                key = ECC.generate(curve="Ed25519")
                fd = os.open(private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="ascii") as target:
                    target.write(key.export_key(format="PEM"))
                self.stdout.write("Signing key created. Keep a secure backup separate from the installer.")

            encoded = public_value(read_signing_key())
            content = f'# Public Ed25519 verification key for customer installations.\nPUBLIC_KEY = "{encoded}"\n'
            if public.exists():
                if public.read_text(encoding="ascii") != content:
                    raise CommandError("Key mismatch. Restore the matching pair from backup.")
            else:
                with public.open("x", encoding="ascii") as target:
                    target.write(content)
        except (OSError, LicenseError, UnicodeError) as error:
            raise CommandError(str(error)) from None
        self.stdout.write(self.style.SUCCESS("Public verification key ready."))
