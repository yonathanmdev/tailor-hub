import base64
import json
import time
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from Cryptodome.Hash import SHA256
from Cryptodome.PublicKey import RSA
from Cryptodome.Signature import pkcs1_15
import build
import release_hook as hook


def enc(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


class DeploymentIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = RSA.generate(2048)

    def token(self, **changes):
        now = int(time.time())
        claims = dict(iss=hook.ISSUER, aud=hook.HOST, repository=hook.REPO,
                      repository_id="1501808850", ref=hook.REF, event_name="workflow_run",
                      sha="b" * 40, nbf=now-5, iat=now, exp=now+300,
                      workflow_ref=f"{hook.REPO}/.github/workflows/notify.yml@{hook.REF}")
        claims.update(changes)
        data = enc(b'{"kid":"test","alg":"RS256"}') + b"." + enc(json.dumps(claims).encode())
        return data + b"." + enc(pkcs1_15.new(self.key).sign(SHA256.new(data)))

    def mock_keys(self):
        jwk = dict(kid="test", kty="RSA", n=enc(self.key.n.to_bytes(256, "big")).decode(),
                   e=enc(self.key.e.to_bytes(3, "big")).decode())
        return patch.object(hook, "urlopen", side_effect=lambda *a, **kw: BytesIO(json.dumps({"keys":[jwk]}).encode()))

    def test_only_matching_signed_build(self):
        with self.mock_keys():
            self.assertEqual(hook.verify(self.token()), "b" * 40)
            for wrong in (self.token()[:-6] + b"AAAAAA", self.token(exp=0),
                          self.token(repository_id="0"), self.token(ref="refs/heads/dev"),
                          self.token(event_name="pull_request"), self.token(workflow_ref="other")):
                with self.assertRaises(ValueError):
                    hook.verify(wrong)

    def test_workflow_targets_packaged_release_hook(self):
        workflow = (build.ROOT / ".github/workflows/notify.yml").read_text()
        self.assertIn(".github/workflows/cpanel.yml", workflow)
        self.assertIn(".merge_commit_sha", workflow)
        self.assertIn(f"https://{hook.HOST}/_deploy/", workflow)
        files = {name: src for src, name in build.sources(mysql=True)}
        self.assertEqual(files["config/release_hook.py"], Path(hook.__file__).resolve())
        self.assertIn('path("_deploy/", release)', files["passenger_wsgi.py"].read_text())
        self.assertIn("shops/qwen_guard.py", files)
        self.assertNotIn("config/hosted_qwen.py", files)

    def test_signed_post_deploys_once_and_requires_active_revision(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        state = root / ".tailor-deploy"
        state.mkdir()
        active = state / "active.json"
        active.write_text(json.dumps({"sha": "a" * 40}))
        token = self.token()
        request = Mock(method="POST", content_type="application/jwt", body=token,
                       META={"CONTENT_LENGTH": str(len(token))})
        request.get_host.return_value = hook.HOST
        self.enterContext(patch.multiple(hook, APP=root, STATE=state))
        self.enterContext(patch("django.http.response.settings", Mock(DEFAULT_CHARSET="utf-8")))
        self.enterContext(self.mock_keys())
        run = self.enterContext(patch.object(hook.subprocess, "run"))
        self.assertEqual(hook.release(request).status_code, 503)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], [hook.PYTHON, str(root / "auto_deploy.py"), "deploy"])
        self.assertEqual(run.call_args.kwargs["cwd"], root)
        active.write_text(json.dumps({"sha": "b" * 40}))
        response = hook.release(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"b" * 40)
        run.assert_called_once()
