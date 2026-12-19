"""Accept only short-lived GitHub Actions identity tokens from notify.yml."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.request import urlopen

from Cryptodome.Hash import SHA256
from Cryptodome.PublicKey import RSA
from Cryptodome.Signature import pkcs1_15
from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

ISSUER = "https://token.actions.githubusercontent.com"
REPO = "yonathanmdev/tailor-hub"
HOST = "tailorhub.ltbdev.com"
REF = "refs/heads/main"
APP = Path("/home/ltbdevmy/tailorhubmysql")
STATE = APP / ".tailor-deploy"
PYTHON = "/home/ltbdevmy/virtualenv/tailorhubmysql/3.11/bin/python3.11_bin"


def decode(part):
    return base64.b64decode(part + b"=" * (-len(part) % 4), altchars=b"-_", validate=True)


def verify(token):
    header, body, signature = token.split(b".")
    meta = json.loads(decode(header))
    claims = json.loads(decode(body))
    now = time.time()
    expected = {
        "iss": ISSUER, "aud": HOST, "repository": REPO, "repository_id": "1501808850",
        "ref": REF, "workflow_ref": f"{REPO}/.github/workflows/notify.yml@{REF}",
        "event_name": "workflow_run",
    }
    if (meta["alg"] != "RS256" or not isinstance(meta["kid"], str)
            or any(claims.get(k) != v for k, v in expected.items())
            or not (claims["nbf"] <= now < claims["exp"] and now-600 < claims["iat"] <= now+30)
            or not re.fullmatch("[0-9a-f]{40}", claims["sha"])):
        raise ValueError("Invalid release identity")
    with urlopen(ISSUER + "/.well-known/jwks", timeout=8) as response:
        keys = json.loads(response.read(131072))["keys"]
    key, = [k for k in keys if k["kid"] == meta["kid"] and k["kty"] == "RSA"]
    n, e = (int.from_bytes(decode(key[k].encode("ascii")), "big") for k in ("n", "e"))
    pkcs1_15.new(RSA.construct((n, e))).verify(SHA256.new(header + b"." + body), decode(signature))
    return claims["sha"]


@csrf_exempt
@login_not_required
@require_POST
def release(request):
    if (request.get_host() not in {HOST, "mekes.ltbdev.com"} or request.content_type != "application/jwt"
            or not STATE.is_dir() or not request.META.get("CONTENT_LENGTH", "").isdigit()
            or not 1 <= int(request.META["CONTENT_LENGTH"]) <= 16384):
        return HttpResponse(status=400)
    try:
        sha = verify(request.body)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        return HttpResponse(status=403)
    except OSError:
        return HttpResponse(status=503)
    active = STATE / "active.json"
    if request.headers.get("X-Mekes-Install") == "qwen":
        current = json.loads(active.read_text())
        if current["sha"] != sha or current["release"] != Path(__file__).resolve().parents[1].name:
            return HttpResponse(status=409)
        folder = STATE / "releases" / current["release"]
        marker = STATE / ("qwen-check-" + sha)
        try:
            marker.touch(exist_ok=False)
        except FileExistsError:
            return HttpResponse(status=409)
        with (STATE / "deploy.log").open("ab") as log:
            result = subprocess.run(
                [PYTHON, "-u", "-m", "config.hosted_qwen"], cwd=folder,
                env={"PYTHONPATH": str(folder / "_packages"), "DJANGO_SETTINGS_MODULE": "config.settings",
                     "DJANGO_DEBUG": "0", "DJANGO_HTTPS": "1", "TAILOR_HOST": HOST},
                timeout=210, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log,
            )
            log.write(result.stdout)
        return HttpResponse(result.stdout, status=200 if result.returncode == 0 else 422, content_type="text/plain")
    if json.loads(active.read_text()).get("sha") != sha:
        # The installer independently validates workflow, repository, branch, digest
        # and latest run, serializes updates and pauses on migration failure.
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        with (STATE / "deploy.log").open("ab") as log:
            subprocess.run([PYTHON, str(APP / "auto_deploy.py"), "deploy"],
                           cwd=APP, env=env, stdin=subprocess.DEVNULL,
                           stdout=log, stderr=subprocess.STDOUT, check=False)
    if json.loads(active.read_text()).get("sha") != sha:
        return HttpResponse(status=503)
    return HttpResponse(sha, content_type="text/plain")
