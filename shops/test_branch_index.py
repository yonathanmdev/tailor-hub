from unittest.mock import MagicMock, patch

from django.core.checks import Warning
from django.test import SimpleTestCase
from django.db import models

from shops.models import Branch


class BranchIndexTests(SimpleTestCase):
    def test_only_verified_0014_index_resolves_expression_warning(self):
        connection = MagicMock(vendor="mysql", mysql_is_mariadb=True)
        cursor = connection.cursor.return_value.__enter__.return_value
        warning = Warning("unsupported", id="models.W044")
        other = Warning("another check", id="models.W099")
        constraint = Branch._meta.constraints[0]
        with patch.object(models.UniqueConstraint, "_check", return_value=[warning, other]):
            for rows in ([], [("name_lower", "lower(name)")],
                         [("name_lower", "upper(name)"), ("shop_id", None)]):
                cursor.fetchall.return_value = rows
                self.assertEqual(constraint._check(Branch, connection), [warning, other])
            cursor.fetchall.return_value = [("name_lower", "lcase(`name`)"), ("shop_id", None)]
            self.assertEqual(constraint._check(Branch, connection), [other])
