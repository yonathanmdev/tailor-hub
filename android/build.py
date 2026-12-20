"""Build and sign the MEKES client with JDK 17 and Android SDK Build Tools 36."""
from hashlib import sha256
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED


HERE = Path(__file__).resolve().parent
DIST = HERE.parent / "dist"
CACHE = Path.home() / ".cache/mekes-android"
SDK = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or CACHE / "sdk")
TOOLS = SDK / "build-tools/36.0.0"
PLATFORM = SDK / "platforms/android-36/android.jar"
SIGNING = Path.home() / ".local/share/mekes-android"


def run(*args):
    subprocess.run(args, check=True)


def signing_files():
    # Keep the same identity across local builds, outside the source and output trees.
    SIGNING.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = SIGNING / "mekes.p12"
    password = SIGNING / "password"
    if key.exists() != password.exists():
        raise SystemExit(f"Restore the missing signing file in {SIGNING} before building again.")
    if not key.exists():
        with password.open("x", encoding="ascii") as file:
            file.write(secrets.token_hex(32) + "\n")
        run("keytool", "-genkeypair", "-keystore", key, "-storetype", "PKCS12",
            "-storepass:file", password, "-alias", "mekes", "-keyalg", "RSA",
            "-keysize", "3072", "-validity", "10000", "-dname", "CN=MEKES Android")
        print(f"Keep a private backup of {SIGNING} to sign updates.")
    return key, password


def build(work):
    # Check contact destinations on the host JVM. Keep tests out of classes.dex.
    tests = work / "tests"
    run("javac", "--release", "8", "-d", tests, HERE / "src/com/ltbdev/mekes/ContactLink.java",
        HERE / "test/ContactLinkTest.java")
    run("java", "-cp", tests, "com.ltbdev.mekes.ContactLinkTest")
    resources, raw, aligned = work / "resources.zip", work / "base.apk", work / "aligned.apk"
    generated, classes = work / "generated", work / "classes"
    classes.mkdir()
    run(TOOLS / "aapt2", "compile", "--dir", HERE / "res", "-o", resources)
    run(TOOLS / "aapt2", "link", "-I", PLATFORM, "--manifest", HERE / "AndroidManifest.xml",
        "--java", generated, "-o", raw, resources)
    boot = os.pathsep.join(map(str, (PLATFORM, TOOLS / "core-lambda-stubs.jar")))
    run("javac", "-encoding", "UTF-8", "-source", "8", "-target", "8", "-bootclasspath", boot,
        "-d", classes, *sorted(generated.rglob("*.java")), *sorted((HERE / "src").rglob("*.java")))
    run(TOOLS / "d8", "--release", "--min-api", "26", "--lib", PLATFORM, "--output", work,
        *sorted(classes.rglob("*.class")))
    with ZipFile(raw, "a", compression=ZIP_DEFLATED) as package:
        package.write(work / "classes.dex", "classes.dex")
    run(TOOLS / "zipalign", "4", raw, aligned)
    key, password = signing_files()
    signed = work / "MEKES.apk"
    run(TOOLS / "apksigner", "sign", "--ks", key, "--ks-key-alias", "mekes",
        "--ks-pass", f"file:{password}", "--v4-signing-enabled", "false", "--out", signed, aligned)
    run(TOOLS / "apksigner", "verify", "--verbose", "--print-certs", signed)
    run(TOOLS / "zipalign", "-c", "4", signed)
    output = DIST / signed.name
    signed.replace(output)
    digest = sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".apk.sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(f"Built {output}")


if __name__ == "__main__":
    os.umask(0o077)
    cached_java = CACHE / "jdk/usr/lib/jvm/java-17-openjdk-amd64"
    if "JAVA_HOME" not in os.environ and cached_java.is_dir():
        os.environ["JAVA_HOME"] = str(cached_java)
    if os.environ.get("JAVA_HOME"):
        os.environ["PATH"] = str(Path(os.environ["JAVA_HOME"]) / "bin") + os.pathsep + os.environ["PATH"]
    if not shutil.which("javac") or not PLATFORM.is_file() or not TOOLS.is_dir():
        raise SystemExit("Set JAVA_HOME and ANDROID_HOME as described in android/README.md.")
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as directory:
        build(Path(directory))
