"""Build the offline Windows edition on x86-64 Ubuntu/WSL with Python 3.14."""
import argparse
import base64
from hashlib import sha256
import importlib.util
from io import BytesIO
import os
from pathlib import Path
import py_compile
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EMBED = "python-3.14.11-embed-amd64.zip"
NATIVE = ("licensing", "limits", "backends")

# Only customer modules may ship. Add future modules here after reviewing them.
MODULES = (
    "customer", "setup_finance_ai",
    "config/__init__", "config/customer_key", "config/middleware",
    "config/settings", "config/urls", "config/wsgi",
    "shops/__init__", "shops/activation", "shops/apps", "shops/forms", "shops/models",
    "shops/urls", "shops/views", "shops/assistant", "shops/size_charts", "shops/schedule", "shops/ethiopian",
    "shops/order_filters", "shops/tracking_dashboard", "shops/finance", "shops/finance_assistant", "shops/finance_llm",
    "shops/delivery", "shops/recovery", "shops/recovery_views",
    "shops/templatetags/__init__", "shops/templatetags/ethiopian", "shops/migrations/__init__",
)


def compile_module(source, destination, relative):
    py_compile.compile(
        str(source), cfile=str(destination / relative.with_suffix(".pyc")),
        dfile=relative.as_posix(), doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
    )


def stage_app(app, native=None):
    """Create a new customer folder. Never modify the developer installation."""
    app.mkdir(parents=True)
    for module in MODULES:
        relative = Path(module + ".py")
        compile_module(ROOT / relative, app, relative)
    for migration in sorted((ROOT / "shops/migrations").glob("[0-9]*.py")):
        compile_module(migration, app, migration.relative_to(ROOT))
    # Override only the temporary copy. The installed edition always requires a license.
    edition = app / "config/edition.py"
    edition.write_text("CUSTOMER = True\n", encoding="utf-8")
    compile_module(edition, app, edition.relative_to(app))
    edition.unlink()
    for module in NATIVE:
        if native is None:  # Python-only test editions use bytecode for these modules.
            relative = Path(f"shops/{module}.py")
            compile_module(ROOT / relative, app, relative)
        else:
            relative = Path(f"shops/{module}.pyd")
            shutil.copyfile(native / relative, app / relative)

    for pattern in (
        "shops/templates/shops/**/*.html",
        "shops/locale/*/LC_MESSAGES/django.mo",
        "static/shops/*.css", "static/shops/*.js", "static/shops/*.svg",
        "static/shops/fonts/*.woff2", "static/shops/fonts/*-LICENSE.txt",
    ):
        for source in sorted(ROOT.glob(pattern)):
            if source.name == "admin.css":
                continue
            target = app / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    for relative in (
        "customer.pyc", "setup_finance_ai.pyc", "config/customer_key.pyc", "config/edition.pyc",
        "shops/migrations/0001_initial.pyc", "shops/migrations/0006_customers.pyc",
        "shops/migrations/0007_measurements.pyc", "shops/migrations/0008_orders.pyc",
        "shops/migrations/0009_fitting_options_and_size_charts.pyc", "shops/size_charts.pyc",
        "shops/migrations/0010_appointment_and_delivery.pyc", "shops/schedule.pyc",
        "shops/migrations/0011_order_status_tracking.pyc", "shops/order_filters.pyc",
        "shops/migrations/0012_password_recovery.pyc", "shops/templates/shops/password_reset.html",
        "shops/migrations/0013_order_deposit.pyc", "shops/finance.pyc", "static/shops/finance.css",
        "shops/templates/shops/finance.html", "shops/templates/shops/finance_summary.html",
        "shops/finance_assistant.pyc", "shops/finance_llm.pyc", "shops/templates/shops/finance_assistant.html",
        "shops/templates/shops/finance_period_options.html", "shops/templates/shops/finance_receipts.html",
        "static/shops/finance_assistant.css",
        "shops/delivery.pyc", "shops/recovery.pyc", "shops/recovery_views.pyc",
        "shops/tracking_dashboard.pyc", "shops/templates/shops/order_status.html",
        "static/shops/tracking_dashboard.css", "static/shops/tracking_list.css", "static/shops/order_status.css",
        "shops/ethiopian.pyc", "shops/templatetags/ethiopian.pyc",
        "shops/templates/shops/schedule.html", "shops/templates/shops/order_dates.html",
        "shops/templates/shops/widgets/ethiopian_date.html",
        "static/shops/calendar.css", "static/shops/calendar.js", "static/shops/schedule.css",
        "shops/locale/am/LC_MESSAGES/django.mo",
        "shops/templates/shops/directory_tools.html", "shops/templates/shops/orders.html",
        "shops/templates/shops/order_form.html", "shops/templates/shops/order_detail.html",
        "shops/templates/shops/customers.html", "shops/templates/shops/customer_detail.html",
        "shops/templates/shops/measurement_form.html", "shops/templates/shops/measurement_detail.html",
        "shops/templates/shops/size_charts.html", "shops/templates/shops/size_chart_form.html",
        "shops/templates/shops/size_fields.html", "shops/templates/shops/measurement_guide.html",
        "shops/templates/shops/custom_size_row.html",
        "static/shops/sizing.js", "static/shops/guide.js", "static/shops/guide.css",
        "shops/templates/shops/base.html", "shops/templates/shops/license.html",
        "static/shops/app.js", "static/shops/style.css",
    ):
        if not (app / relative).stat().st_size:
            raise ValueError(f"Empty required file: {relative}")
    if any(app.rglob("*.py")):
        raise ValueError("Unexpected application source")


def add_runtime(app, archive):
    with zipfile.ZipFile(archive) as runtime:
        with zipfile.ZipFile(BytesIO(runtime.read("python314.zip"))) as stdlib:
            if stdlib.read("os.pyc")[:4] != importlib.util.MAGIC_NUMBER:
                raise ValueError("Use the same Python bytecode version as the embedded runtime")
        runtime.extractall(app)
    # Isolate this process from system Python, PYTHONPATH and user site-packages.
    (app / "python314._pth").write_bytes(b"python314.zip\r\n.\r\npackages\r\n")

    add_dependencies(app / "packages")
    validate_binaries(app)


def add_dependencies(packages):
    """Extract only the checksum-pinned Windows dependencies."""
    required = set((ROOT / "requirements.txt").read_text().lower().splitlines())
    for line in (HERE / "wheels.sha256").read_text().splitlines():
        checksum, filename = line.split()
        wheel = ROOT / filename
        name, version, _ = wheel.name.split("-", 2)
        required.remove(f"{name}=={version}")
        if not filename.endswith(("-none-any.whl", "-win_amd64.whl")):
            raise ValueError(f"Unsupported wheel: {filename}")
        if sha256(wheel.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Wheel checksum failed: {filename}")
        with zipfile.ZipFile(wheel) as package:
            files = (s for s in package.namelist() if not s.startswith("Cryptodome/SelfTest/"))
            package.extractall(packages, members=files)
    if required:
        raise ValueError(f"Missing Windows wheels: {required}")


def validate_binaries(app):
    for path in app.rglob("*"):
        if path.suffix.lower() in (".dll", ".pyd", ".exe"):
            check_x64(path)
        if path.name.lower() == ".env" or path.suffix.lower() in (".so", ".sqlite3", ".pem", ".key"):
            raise ValueError(f"Unexpected customer file: {path}")


def check_x64(path):
    with path.open("rb") as f:
        if f.read(2) == b"MZ":
            f.seek(0x3C)
            f.seek(struct.unpack("<I", f.read(4))[0])
            if f.read(6) == b"PE\x00\x00\x64\x86":
                return
    raise ValueError(f"Expected a Windows x64 binary: {path}")


def manifest(folder):
    return {p.relative_to(folder): sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}


def owner_guide(output):
    """Embed the licensed font so file:// previews also work on Windows."""
    assets = ROOT / "static" / "shops"
    guide = (HERE / "Test-License-am.html").read_text(encoding="utf-8")
    font = (assets / "fonts" / "noto-sans-ethiopic.woff2").read_bytes()
    license_text = (assets / "fonts" / "noto-sans-ethiopic-LICENSE.txt").read_text(encoding="utf-8")
    css = (assets / "ethiopic.css").read_text(encoding="utf-8").replace(
        "fonts/noto-sans-ethiopic.woff2", "data:font/woff2;base64," + base64.b64encode(font).decode("ascii")
    )
    guide = guide.replace('@import url("../static/shops/ethiopic.css");', f"/* {license_text} */\n{css}")
    guide = guide.replace("../dist/TailorHub-Customer-Test.zip", "TailorHub-Customer-Test.zip")
    output.write_text(guide, encoding="utf-8")


def customer_test_zip(temp):
    """Build a blank customer edition for a PC with 64-bit CPython 3.14."""
    folder = temp / "TailorHub-Customer-Test"
    app = folder / "app"
    stage_app(app)
    add_dependencies(app)
    validate_binaries(app)
    shutil.copyfile(HERE / "Customer-Test-am.txt", folder / "START-HERE.txt")
    files = manifest(folder)
    for path in files:
        if (path.suffix.lower() in {".exe", ".thlicense", ".pfx", ".p12"}
                or path.name in {".secret_key", "admin.pyc", "issuer.pyc"}
                or path.parts[:3] == ("app", "shops", "management")
                or path.parts[0] == "data"):
            raise ValueError(f"Unexpected test bundle file: {path}")
    archive = temp / (folder.name + ".zip")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for path in sorted(files):
            package.write(folder / path, folder.name + "/" + path.as_posix())
    with zipfile.ZipFile(archive) as package:
        if package.testzip() is not None:
            raise ValueError("Corrupt customer archive")
    output = ROOT / "dist" / archive.name
    output.parent.mkdir(exist_ok=True)
    shutil.copyfile(archive, output)
    checksum = sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".zip.sha256").write_text(f"{checksum}  {output.name}\n", encoding="ascii")
    owner_guide(output.parent / "TailorHub-Owner-Guide-am.html")
    print(f"Verified {len(files)} files in {output}")
    print(f"SHA-256: {checksum}")


def build(cache, temp):
    subprocess.run(["sh", HERE / "fetch.sh", cache], check=True)
    tools = temp / "tools/usr"
    for archive in ("nsis_3.10-2ubuntu2_amd64.deb", "nsis-common_3.10-2ubuntu2_all.deb",
                    "7zip_26.00+dfsg-1_amd64.deb"):
        subprocess.run(["dpkg-deb", "-x", cache / archive, tools.parent], check=True)
    runtime = cache / EMBED
    native = temp / "native"
    subprocess.run([sys.executable, HERE / "native/build.py", "--output", native,
                    "--python-zip", runtime], check=True, cwd=ROOT)
    app = temp / "app"
    stage_app(app, native)
    add_runtime(app, runtime)

    installer = temp / "TailorHub-Setup.exe"
    subprocess.run([tools / "bin/makensis", "-V2", "-WX", f"-DPAYLOAD={app}",
                    f"-DOUTPUT={installer}", HERE / "installer.nsi"],
                   check=True, env={**os.environ, "NSISDIR": str(tools / "share/nsis")})
    check_x64(installer)
    extracted = temp / "verified"
    subprocess.run([tools / "lib/7zip/7z", "x", "-bd", "-bso0", f"-o{extracted}",
                    installer], check=True)
    payload = manifest(app)
    if manifest(extracted / "app.new") != payload:
        raise ValueError("Installer contents do not match the staged application")
    output = ROOT / "dist" / installer.name
    output.parent.mkdir(exist_ok=True)
    shutil.copyfile(installer, output)
    print(f"Verified {len(payload)} files in {output}")
    print(f"SHA-256: {sha256(output.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 14):
        sys.exit("This build requires Python 3.14.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/tailor-win-build")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--linux-stage", type=Path,
                      help="Only create an app folder for Linux smoke tests in a fresh directory.")
    mode.add_argument("--customer-zip", action="store_true",
                      help="Create the Windows customer test ZIP for an existing Python 3.14 x64.")
    options = parser.parse_args()
    if options.linux_stage:
        options.linux_stage.mkdir(parents=True)
        stage_app(options.linux_stage / "app")
    else:
        with tempfile.TemporaryDirectory(prefix="tailor-installer-") as directory:
            if options.customer_zip:
                customer_test_zip(Path(directory))
            else:
                build(options.cache.resolve(), Path(directory))
