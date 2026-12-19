"""One-time, bounded installation of the MEKES topic classifier outside releases."""
from hashlib import sha256
from pathlib import Path
import fcntl
import os
import resource
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.request import Request, urlopen

from config.setup_finance_ai import MODEL, RUNTIMES, unpack

# On EL9, use a private C++ runtime for this binary only if the system one is too old.
CPP = (
    "https://conda.anaconda.org/conda-forge/linux-64/libstdcxx-ng-12.2.0-h46fd767_19.tar.bz2",
    "0289e6a7b9a5249161a3967909e12dcfb4ab4475cdede984635d3fb65c606f08",
    4498056,
)


def download(path, asset):
    url, digest, size = asset
    print("Fetching", path.name, flush=True)
    h = sha256()
    with urlopen(Request(url, headers={"User-Agent": "MEKES-setup/1.0"}), timeout=30) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Non-HTTPS download")
        start = time.monotonic()
        with path.open("xb") as out:
            while chunk := response.read(512 * 1024):
                if out.tell() + len(chunk) > size:
                    raise ValueError("Download exceeds expected size")
                h.update(chunk)
                out.write(chunk)
                # Keep average writes under a third of the account's 30 MB/s quota.
                time.sleep(max(0, start + out.tell() / 9_000_000 - time.monotonic()))
            if out.tell() != size or h.hexdigest() != digest:
                raise ValueError("Unexpected file size or digest")


def runtime(tmp, stage):
    archive = tmp / "runtime.tar.gz"
    download(archive, RUNTIMES["linux"])
    folder = stage / "bin"
    unpack(archive, folder)
    command = [str(folder / "llama-completion"), "--version"]
    env = {"LD_LIBRARY_PATH": str(folder), "OMP_NUM_THREADS": "1"}
    result = subprocess.run(command, env=env, capture_output=True, timeout=5)
    if result.returncode and b"GLIBCXX_3.4.30" in result.stderr:
        package = tmp / "cpp.tar.bz2"
        download(package, CPP)
        with tarfile.open(package) as tf:
            member = tf.getmember("lib/libstdc++.so.6.0.30")
            if not member.isfile():
                raise ValueError("Invalid C++ runtime")
            with tf.extractfile(member) as src, (folder / "libstdc++.so.6").open("xb") as dst:
                shutil.copyfileobj(src, dst)
        result = subprocess.run(command, env=env, capture_output=True, timeout=5)
    if result.returncode:
        print("Runtime unavailable", result.returncode, result.stderr[:280], flush=True)
        raise RuntimeError("Incompatible host")


def probe(stage):
    import django
    from unittest.mock import patch
    django.setup()
    from django.conf import settings
    from shops.assistant import TOPICS
    from shops import finance_llm

    if not settings.HOSTED_QWEN:
        raise RuntimeError("Hosted safeguards required")
    (stage / "enabled").touch()
    before = time.monotonic()
    # Record diagnostics for this synthetic input only. Production queries never log text.
    run = subprocess.run

    def run_sample(command, **kwargs):
        kwargs.update(check=False, stderr=subprocess.PIPE)
        result = run(command, **kwargs)
        print("Classifier status", result.returncode, "response", repr(result.stdout[:80]), flush=True)
        if result.returncode:
            print("Classifier error", result.stderr[-6500:], file=sys.stderr)
        result.check_returncode()
        return result

    with patch.object(subprocess, "run", side_effect=run_sample):
        topic = finance_llm.predict("How much came into the till today?", extra=TOPICS)
    elapsed = time.monotonic() - before
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    peak = usage.ru_maxrss / 1024
    cpu = usage.ru_stime + usage.ru_utime
    print(f"Probe topic={topic} wall={elapsed:.2f}s CPU={cpu:.2f}s peak={peak:.1f}MiB", flush=True)
    if topic != "paid" or elapsed > 12 or peak > 1000 or cpu > 11:
        raise RuntimeError("Probe outside budget")
    if finance_llm.predict("How much came into the till today?", extra=TOPICS) is not None:
        raise RuntimeError("Cooldown failed")


def main():
    os.umask(0o077)
    os.nice(5)
    root = Path(__file__).resolve().parents[1]
    if root.parent.name != "releases" or root.parent.parent.name != ".tailor-deploy":
        raise RuntimeError("Managed release required")
    app = root.parents[2]
    destination = app / ".mekes-qwen"
    with (app / ".tailor-deploy" / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if destination.exists():
            print("Model directory already present. Unchanged.")
            return
        if shutil.disk_usage(app).free < 2 * 1024**3:
            raise RuntimeError("Insufficient free space")
        with tempfile.TemporaryDirectory(dir=app, prefix=".mekes-install-") as directory:
            tmp = Path(directory)
            stage = tmp / "verified"
            stage.mkdir()
            runtime(tmp, stage)
            download(stage / "model.gguf", MODEL)
            from django.conf import settings
            if settings.FINANCE_AI_DIR != destination:
                raise RuntimeError("Wrong installation path")
            settings.FINANCE_AI_DIR = stage
            try:
                probe(stage)
            finally:
                settings.FINANCE_AI_DIR = destination
            stage.rename(destination)
            print("Enabled", flush=True)


if __name__ == "__main__":
    main()
