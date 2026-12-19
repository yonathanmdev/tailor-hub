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
            for rows in ([], [("name_lower", 0, None)],
                         [("name_lower", 1, None), ("shop_id", 1, None)]):
                cursor.fetchall.return_value = rows
                self.assertEqual(constraint._check(Branch, connection), [warning, other])
            cursor.fetchall.return_value = (("name_lower", 0, None), ("shop_id", 0, None))
            cursor.fetchone.return_value = ("upper(name)",)
            self.assertEqual(constraint._check(Branch, connection), [warning, other])
            cursor.fetchone.return_value = ("lcase(`name`)",)
            self.assertEqual(constraint._check(Branch, connection), [other])
