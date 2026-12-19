"""Install the optional local Qwen finance model and llama.cpp CPU runtime."""
import argparse
from hashlib import sha256
from pathlib import Path
import platform
import shutil
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
import zipfile


MODEL = (
    "https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/"
    "6ab461498e2023f6e3c1baea90a8f0fe38ab64d0/Qwen3.5-0.8B-Q4_K_M.gguf",
    "bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517",
    532_517_120,
)
RELEASE = "https://github.com/ggml-org/llama.cpp/releases/download/b13494/llama-b13494-bin-"
RUNTIMES = {
    "linux": (
        RELEASE + "ubuntu-x64.tar.gz",
        "915b07b75f909bde5609a7632738b19c3beff3f802b0af9cf014d39669248cb1",
        24_789_697,
    ),
    "win32": (
        RELEASE + "win-cpu-x64.zip",
        "60d3182c9ef369847771545e47a28904823e3309ca5c36044f1ab503c00acf9f",
        27_699_250,
    ),
}


def fetch(destination, asset, source):
    url, expected, size = asset
    print(f"{'Copying' if source else 'Downloading'} {destination.name} …", flush=True)
    request = Request(url, headers={"User-Agent": "TailorHubSetup/1.0"})
    data = (source / destination.name).open("rb") if source else urlopen(request, timeout=90)
    digest = sha256()
    with data, destination.open("xb") as out:
        while chunk := data.read(1024 * 1024):
            if out.tell() + len(chunk) > size:
                raise SystemExit(f"Unexpected size for {destination.name}. Nothing was installed.")
            digest.update(chunk)
            out.write(chunk)
            if not source:
                print(f"\r{out.tell() / size:.0%}", end="", flush=True)
    if not source:
        print()
    if digest.hexdigest() != expected:
        raise SystemExit(f"Checksum mismatch for {destination.name}. Nothing was installed.")


def unpack(archive, folder):
    """Copy only the executable and shared libraries, ignoring archive paths."""
    folder.mkdir()
    windows = archive.suffix == ".zip"
    executable = "llama-completion.exe" if windows else "llama-completion"
    with zipfile.ZipFile(archive) if windows else tarfile.open(archive) as package:
        names = package.namelist() if windows else package.getnames()
        for member in names:
            name = Path(member).name
            if name != executable and not name.endswith(".dll") and ".so" not in name:
                continue
            stream = package.open(member) if windows else package.extractfile(member)
            with stream, (folder / name).open("xb") as out:
                shutil.copyfileobj(stream, out)
    (folder / executable).chmod(0o700)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    home = Path(__file__).resolve().parent
    if (home / "customer.pyc").is_file():
        home = home.parent / "data"  # Keep the Windows model across upgrades.
    elif home.name == "config" and (home / "settings.py").is_file():
        home = home.parent  # cPanel package
    parser.add_argument("--directory", type=Path, default=home / ".finance-ai",
                        help="Installation folder. Defaults to .finance-ai in the Tailor Hub data folder.")
    parser.add_argument("--from-dir", type=Path, help="Use a local model.gguf and runtime.tar.gz or runtime.zip.")
    args = parser.parse_args()
    if sys.platform not in RUNTIMES or platform.machine().lower() not in ("amd64", "x86_64"):
        parser.error("This installer supports x64 Linux and Windows.")
    target = args.directory.expanduser().absolute()
    if target.exists():
        parser.error(f"{target} already exists. Move it aside before reinstalling.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temporary:
        stage = Path(temporary) / "verified"
        stage.mkdir(mode=0o700)
        archive = Path(temporary) / ("runtime.zip" if sys.platform == "win32" else "runtime.tar.gz")
        fetch(archive, RUNTIMES[sys.platform], args.from_dir)
        unpack(archive, stage / "bin")
        fetch(stage / "model.gguf", MODEL, args.from_dir)
        stage.rename(target)
    print(f"Installed the finance model in {target}.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, tarfile.TarError, zipfile.BadZipFile) as error:
        sys.exit(f"Finance AI setup failed. {error}")
