"""Exercise deployment without accessing GitHub, cPanel or live shop data."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request
from zipfile import ZipFile

import auto_deploy as deploy
from merged_pr import is_merged


SHA = "a" * 40
RUN = dict(id=57, head_sha=SHA, run_number=9, run_attempt=2, event="push",
           head_branch="main", status="completed", conclusion="success",
           path=".github/workflows/cpanel.yml", repository=dict(id=deploy.REPOSITORY_ID),
           head_repository=dict(id=deploy.REPOSITORY_ID))


def archive(files):
    data = BytesIO()
    with ZipFile(data, "w") as out:
        for name, contents in files.items():
            out.writestr(name, contents)
    return data.getvalue()


def package(**extra):
    files = dict.fromkeys((*deploy.ENTRYPOINTS, "config/settings.py", "config/cpanel_mysql.py",
                          "config/base_settings.py", "shops/models.py", "requirements.txt",
                          "static/shops/style.css"), "test")
    return archive({**files, **extra})


class GitHubTests(unittest.TestCase):
    def setUp(self):
        self.client = deploy.GitHub("dummy")
        self.client.get = Mock()

    def test_only_merged_pr_to_this_repository_and_commit(self):
        base = dict(ref="main", repo=dict(full_name=deploy.REPOSITORY))
        pr = dict(merged_at="2026-01-01", base=base, merge_commit_sha=SHA)
        self.assertTrue(is_merged([pr], deploy.REPOSITORY, SHA))
        for pulls in ([], [dict(pr, merged_at=None)], [dict(pr, merge_commit_sha="b" * 40)],
                      [dict(pr, base=dict(base, ref="feature"))],
                      [dict(pr, base=dict(base, repo=dict(full_name="someone/fork")))]):
            self.assertFalse(is_merged(pulls, deploy.REPOSITORY, SHA))

    def test_success_only(self):
        for run in ([], [dict(RUN, conclusion="failure")], [dict(RUN, status="in_progress")]):
            self.client.get.return_value = {"workflow_runs": run}
            self.assertIsNone(self.client.latest())
        self.client.get.return_value = {"workflow_runs": [RUN]}
        self.assertEqual(self.client.latest(), RUN)

    def test_wrong_event_repository_branch_or_workflow_rejected(self):
        for change in (dict(head_branch="feature"), dict(event="pull_request"), dict(path="other"),
                       dict(head_repository={"id": 1}), dict(repository={"id": 1}), dict(head_sha="")):
            self.client.get.return_value = {"workflow_runs": [dict(RUN, **change)]}
            with self.assertRaises(deploy.DeployError):
                self.client.latest()

    def test_matching_artifact_validated(self):
        data = archive({deploy.PACKAGE: b"payload"})
        artifact = dict(id=7, name=f"tailorhub-{SHA}-2", expired=False,
                        digest="sha256:" + hashlib.sha256(data).hexdigest())
        self.client.get.side_effect = [{"artifacts": [artifact]}, data]
        self.assertEqual(self.client.package(RUN), b"payload")
        self.client.get.side_effect = [{"artifacts": [artifact]}, data + b"changed"]
        with self.assertRaisesRegex(deploy.DeployError, "SHA-256"):
            self.client.package(RUN)
        self.client.get.side_effect = [{"artifacts": [dict(artifact, expired=True)]}]
        with self.assertRaisesRegex(deploy.DeployError, "expired"):
            self.client.package(RUN)

    def test_direct_push_or_previous_attempt_cannot_deploy(self):
        for records in ([], [dict(name=f"tailorhub-{SHA}-1")]):
            self.client.get.return_value = {"artifacts": records}
            self.assertIsNone(self.client.package(RUN))

    def test_no_credentials_on_storage_redirect(self):
        handler = deploy.SecureRedirect()
        request = Request(self.client.url, headers={"Authorization": "Bearer dummy"})
        redirected = handler.redirect_request(request, None, 302, "", {}, "https://example.org/zip")
        self.assertFalse(redirected.has_header("Authorization"))
        with self.assertRaises(deploy.DeployError):
            handler.redirect_request(request, None, 302, "", {}, "http://example.org/zip")


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        state = root / ".tailor-deploy"
        self.enterContext(patch.multiple(
            deploy, APP=root, STATE=state, RELEASES=state / "releases", ACTIVE=state / "active.json",
            ACCESS=state / "access.json", PAUSE=state / "paused"))
        deploy.RELEASES.mkdir(parents=True)
        for name in (*deploy.SHARED, *deploy.ENTRYPOINTS):
            (root / name).write_text("original")
        self.client = Mock()
        self.client.latest.return_value = RUN
        self.client.package.return_value = package()
        self.prepare = self.enterContext(patch.object(deploy, "prepare"))
        self.migrate = self.enterContext(patch.object(deploy, "migrate_and_check"))

    def test_setup_for_public_repository_and_hidden_token(self):
        output = StringIO()
        with patch.object(deploy, "getpass", return_value="dummy_credential"), \
                patch.object(deploy.GitHub, "get", side_effect=[
                    dict(id=deploy.REPOSITORY_ID, default_branch="main", private=False),
                    dict(state="active", path=RUN["path"])]), redirect_stdout(output):
            deploy.setup()
        self.assertEqual(deploy.ACCESS.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(deploy.ACCESS.read_text()), {"token": "dummy_credential"})
        self.assertNotIn("dummy_credential", output.getvalue())
        self.assertIn("auto_deploy.py poll", output.getvalue())

    def test_setup_does_not_replace_existing_token_if_repository_changed(self):
        deploy.save(deploy.ACCESS, {"token": "previous"})
        with patch.object(deploy, "getpass", return_value="replacement"), \
                patch.object(deploy.GitHub, "get", return_value=dict(id=1, default_branch="main")), \
                redirect_stdout(StringIO()), self.assertRaises(deploy.DeployError):
            deploy.setup()
        self.assertEqual(json.loads(deploy.ACCESS.read_text()), {"token": "previous"})

    def test_cron_check_updates_status_without_deploying_a_direct_push(self):
        deploy.save(deploy.ACCESS, {"token": "dummy"})
        self.client.package.return_value = None
        output = StringIO()
        with patch.object(deploy, "GitHub", return_value=self.client), redirect_stdout(output), \
                patch.object(deploy.os, "umask"), patch.object(deploy.sys, "argv", ["auto_deploy.py", "poll"]):
            deploy.main()
            self.assertEqual(output.getvalue(), "")
            deploy.sys.argv[1] = "status"
            deploy.main()
        self.assertIn("Last cron check:", output.getvalue())
        self.assertIn("no merged PR artifact", output.getvalue())
        self.prepare.assert_not_called()
        self.migrate.assert_not_called()

    def test_zip_rejects_private_paths_and_traversal_before_extraction(self):
        for name in ("../unexpected", "shops/../../unexpected", ".env", "config/customer_key.py",
                     "static/.secret_key", "/absolute", "shops/db.sqlite3"):
            with self.assertRaises(deploy.DeployError):
                deploy.unpack(package(**{name: "test"}), deploy.RELEASES)
            self.assertEqual(list(deploy.RELEASES.iterdir()), [])

    def test_install_idempotence_and_revert_to_original(self):
        self.assertEqual(deploy.deploy(self.client), "deployed " + SHA)
        current = deploy.active()
        folder = deploy.RELEASES / current["release"]
        for name in deploy.SHARED:
            self.assertTrue((folder / name).samefile(deploy.APP / name))
            self.assertEqual((folder / name).read_text(), "original")
        self.assertTrue((deploy.APP / "tmp/restart.txt").is_file())
        self.assertEqual(deploy.deploy(self.client), "already current")
        self.migrate.assert_called_once()
        deploy.switch(current["previous"])
        for name in deploy.ENTRYPOINTS:
            self.assertEqual((deploy.APP / name).read_text(), "original")
        self.assertEqual(deploy.active(), {})

    def test_rollback_after_two_releases_preserves_shared_files_and_qwen(self):
        marker = deploy.APP / ".mekes-qwen" / "enabled"
        marker.parent.mkdir()
        marker.write_text("enabled")
        self.assertEqual(deploy.deploy(self.client), "deployed " + SHA)
        first_release = deploy.active()["release"]
        self.client.latest.return_value = dict(RUN, id=58, head_sha="b" * 40, run_number=10)
        self.assertEqual(deploy.deploy(self.client), "deployed " + "b" * 40)
        self.assertNotEqual(deploy.active()["release"], first_release)
        self.migrate.reset_mock()
        with patch.object(deploy.os, "umask"), redirect_stdout(StringIO()), \
                patch.object(deploy.sys, "argv", ["auto_deploy.py", "rollback"]):
            deploy.main()
        self.assertEqual(deploy.active()["sha"], SHA)
        self.assertEqual(deploy.active()["release"], first_release)
        self.assertTrue(deploy.PAUSE.exists())
        self.migrate.assert_not_called()
        self.assertEqual(marker.read_text(), "enabled")
        for name in deploy.SHARED:
            self.assertEqual((deploy.RELEASES / first_release / name).read_text(), "original")

    def test_newer_run_cancels_staging_before_migration(self):
        self.client.latest.side_effect = [RUN, dict(RUN, id=58)]
        self.assertEqual(deploy.deploy(self.client), "superseded")
        self.migrate.assert_not_called()
        self.assertEqual(list(deploy.RELEASES.iterdir()), [])

    def test_migration_failure_pauses_on_last_working_release(self):
        deploy.deploy(self.client)
        before = deploy.active()
        self.client.latest.return_value = dict(RUN, head_sha="b" * 40, run_number=10)
        self.migrate.side_effect = deploy.DeployError("failure")
        with self.assertRaises(deploy.DeployError):
            deploy.deploy(self.client)
        self.assertEqual(deploy.active(), before)
        self.assertEqual(deploy.deploy(self.client), "paused")
        self.assertEqual(len(list(deploy.RELEASES.iterdir())), 1)

    def test_overlapping_cron_runs_are_locked_out(self):
        with deploy.lock(), self.assertRaises(deploy.DeployError), deploy.lock():
            self.fail("Second process entered the critical section")
