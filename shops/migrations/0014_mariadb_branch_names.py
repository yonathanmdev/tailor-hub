from django.db import migrations


def add_branch_index(apps, schema_editor):
    # MariaDB skips the functional unique index in 0001. Index the same
    # expression via a generated column so concurrent writes are covered too.
    db = schema_editor.connection
    if db.vendor == "mysql" and db.mysql_is_mariadb:
        schema_editor.execute(
            "ALTER TABLE shops_branch "
            "ADD COLUMN IF NOT EXISTS name_lower varchar(80) GENERATED ALWAYS AS (LOWER(name)) PERSISTENT, "
            "ADD UNIQUE INDEX IF NOT EXISTS unique_branch_in_shop (name_lower, shop_id)"
        )


def remove_branch_index(apps, schema_editor):
    db = schema_editor.connection
    if db.vendor == "mysql" and db.mysql_is_mariadb:
        schema_editor.execute(
            "ALTER TABLE shops_branch DROP INDEX unique_branch_in_shop, DROP COLUMN name_lower"
        )


class Migration(migrations.Migration):
    dependencies = [("shops", "0013_order_deposit")]
    operations = [migrations.RunPython(add_branch_index, remove_branch_index, atomic=False)]
