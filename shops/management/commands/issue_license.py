from pathlib import Path
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from shops.issuer import issue_license
from shops.licensing import LicenseError
from shops.models import Shop


class Command(BaseCommand):
    help = "Sign an active shop's offline license for one device."

    def add_arguments(self, parser):
        parser.add_argument("shop_id", type=UUID)
        parser.add_argument("device_id")
        parser.add_argument("--output", type=Path, required=True)

    def handle(self, shop_id, device_id, output, **options):
        try:
            shop = Shop.objects.get(pk=shop_id)
            license_bytes = issue_license(shop, device_id)
            with Path(output).open("xb") as target:
                target.write(license_bytes)
        except Shop.DoesNotExist:
            raise CommandError("No shop with this UUID was found.") from None
        except (OSError, LicenseError) as error:
            raise CommandError(str(error)) from None
        self.stdout.write(self.style.SUCCESS(f"License written to {output}"))
