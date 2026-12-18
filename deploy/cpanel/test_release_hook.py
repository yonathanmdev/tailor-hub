import base64
import json
import time
import unittest
from io import BytesIO
from unittest.mock import patch

from Cryptodome.Hash import SHA256
from Cryptodome.PublicKey import RSA
from Cryptodome.Signature import pkcs1_15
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

    def test_only_matching_signed_build(self):
        jwk = dict(kid="test", kty="RSA", n=enc(self.key.n.to_bytes(256, "big")).decode(),
                   e=enc(self.key.e.to_bytes(3, "big")).decode())
        with patch.object(hook, "urlopen", side_effect=lambda *a, **kw: BytesIO(json.dumps({"keys":[jwk]}).encode())):
            self.assertEqual(hook.verify(self.token()), "b" * 40)
            for wrong in (self.token()[:-6] + b"AAAAAA", self.token(exp=0),
                          self.token(repository_id="0"), self.token(ref="refs/heads/dev"),
                          self.token(event_name="pull_request"), self.token(workflow_ref="other")):
                with self.assertRaises(ValueError):
                    hook.verify(wrong)
