"""Build a fresh Linux cPanel upload. Never package a working installation."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MODULES = {
    "config": "__init__ edition middleware settings urls wsgi",
    "shops": (
        "__init__ activation admin apps assistant backends delivery ethiopian finance finance_assistant finance_llm "
        "forms issuer licensing qwen_guard "
        "limits models order_filters recovery recovery_views schedule size_charts tracking_dashboard urls views"
    ),
    "shops/templatetags": "__init__ ethiopian",
    "shops/migrations": "__init__",
}


def sources(mysql):
    for name in ("manage.py", "requirements.txt"):
        yield ROOT / name, name
    yield ROOT / "setup_finance_ai.py", "config/setup_finance_ai.py"
    for name in ("passenger_wsgi.py", "cpanel_setup.py"):
        yield HERE / name, name
    if mysql:
        yield HERE / "release_hook.py", "config/release_hook.py"
        yield HERE / "hosted_qwen.py", "config/hosted_qwen.py"
        driver = "pymysql-1.2.4-py3-none-any.whl"
        yield HERE / driver, f"wheels/{driver}"
        yield HERE / "cpanel_mysql.py", "config/cpanel_mysql.py"
        yield HERE / "mysql_settings.py", "config/settings.py"
    for directory, modules in MODULES.items():
        for module in modules.split():
            name = f"{directory}/{module}.py"
            target = "config/base_settings.py" if mysql and name == "config/settings.py" else name
            yield ROOT / name, target
    for pattern in (
        "shops/migrations/[0-9]*.py", "shops/templates/**/*.html", "shops/locale/*/LC_MESSAGES/django.mo",
        "static/shops/*.css", "static/shops/*.js", "static/shops/*.svg",
        "static/shops/fonts/*.woff2", "static/shops/fonts/*-LICENSE.txt",
        "wheels/*-none-any.whl", "wheels/*manylinux*x86_64.whl",
    ):
        for path in sorted(ROOT.glob(pattern)):
            yield path, path.relative_to(ROOT).as_posix()


def main():
    parser = argparse.ArgumentParser()
    server = parser.add_mutually_exclusive_group()
    server.add_argument("--mysql", action="store_true", help="Build the MySQL-compatible cPanel ZIP.")
    server.add_argument("--mariadb", action="store_true", help="Build the MariaDB-compatible cPanel ZIP.")
    args = parser.parse_args()
    suffix = "-MariaDB" if args.mariadb else "-MySQL" if args.mysql else ""
    name = f"TailorHub-cPanel{suffix}.zip"
    output = ROOT / "dist" / name
    output.parent.mkdir(exist_ok=True)
    temp = output.with_suffix(".zip.tmp")
    with ZipFile(temp, "w", compression=ZIP_DEFLATED) as archive:
        for path, name in sources(args.mysql or args.mariadb):
            if path.resolve() != path or not path.is_file():
                raise ValueError(f"Missing or linked package file: {name}")
            archive.write(path, name)
    with ZipFile(temp) as archive:
        if archive.testzip() is not None:
            raise ValueError("Invalid cPanel archive")
        print(f"Verified {len(archive.namelist())} files.")
    temp.replace(output)
    print(output)


if __name__ == "__main__":
    main()
