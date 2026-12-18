"""Cross-compile only the customer's policy modules for 64-bit Windows."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
MODULES = ("licensing", "limits", "backends")
RUNTIME_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
HEADERS = Path("/usr/include/python3.14")


def verify(path, digest):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise SystemExit(f"Invalid build input {path}. Run windows/fetch.sh again.")


def prepare(work, runtime):
    """Use a temporary compiler prefix. Nothing is installed on the host."""
    verify(runtime, RUNTIME_SHA256)
    with ZipFile(runtime) as archive:
        archive.extract("python314.dll", work)

    # Use 3.14 headers with CPython's Windows-specific build configuration.
    shutil.copytree(HEADERS, work / "include")
    for line in Path(__file__).with_name("inputs.txt").read_text().splitlines():
        digest, url = line.split()
        path = runtime.parent / Path(url).name
        verify(path, digest)
        if path.suffix == ".deb":
            subprocess.run(["dpkg-deb", "-x", path, work], check=True)
        elif path.name == "pyconfig.h":
            shutil.copyfile(path, work / "include" / "pyconfig.h")

    return dict(
        os.environ, PATH=f"{work}/usr/bin:{os.environ['PATH']}",
        PYTHONPATH=str(work / "usr/lib/python3/dist-packages"),
        PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0", LC_ALL="C.UTF-8",
    )


def compile_module(work, env, module):
    source = Path("shops") / f"{module}.py"
    shutil.copyfile(ROOT / source, work / source)
    subprocess.run([
        sys.executable, "-s", "-m", "cython", "-3", "--module-name", f"shops.{module}",
        "-X", "annotation_typing=False", "-X", "binding=True", "--no-docstrings",
        "-X", "emit_code_comments=False", "-o", f"{module}.c", source,
    ], check=True, cwd=work, env=env)

    # Link against the actual interpreter shipped in the installer.
    target = f"{module}.pyd"
    subprocess.run([
        "x86_64-w64-mingw32-gcc-posix", "-DNDEBUG", "-O2", "-shared", "-s",
        "-static-libgcc", "-Wl,--no-insert-timestamp,--dynamicbase,--nxcompat",
        "-Iinclude", "-o", target, f"{module}.c", "python314.dll",
    ], check=True, cwd=work, env=env)
    info = subprocess.check_output([
        "x86_64-w64-mingw32-objdump", "-p", target,
    ], cwd=work, env=env, text=True)
    imports = set(re.findall(r"dll name: (\S+)", info.lower()))
    if (f"PyInit_{module}" not in info or "pei-x86-64" not in info
            or imports != {"kernel32.dll", "msvcrt.dll", "python314.dll"}):
        raise SystemExit(f"Unexpected native module format or dependencies in {target}: {imports}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 14) or not (HEADERS / "Python.h").is_file():
        parser.error("Build on Ubuntu 26.04 x86-64 with python3.14 and libpython3.14-dev.")
    with TemporaryDirectory(prefix="tailor-native-") as tmp:
        work = Path(tmp)
        env = prepare(work, args.python_zip.resolve())
        (work / "shops").mkdir()
        for module in MODULES:
            compile_module(work, env, module)
        target = args.output / "shops"
        target.mkdir(parents=True, exist_ok=True)
        for module in MODULES:
            shutil.copyfile(work / f"{module}.pyd", target / f"{module}.pyd")


if __name__ == "__main__":
    main()
