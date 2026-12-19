# Windows customer edition

The build creates `dist/TailorHub-Setup.exe`, a per-user x64 installer with
CPython, Django, SQLite, fonts and the web application. The current build is
**unsigned**. Windows Smart App Control blocked it during installation testing.
Keep this build for development until the publisher signing steps below are complete.

## Try license issuance with two browser tabs

Open the [Amharic walkthrough](../dist/TailorHub-Owner-Guide-am.html) in a browser.
The `--customer-zip` command below generates this owner guide separately from the ZIP.
The first option uses the customer's WSL preview on port 8099 and the issuer's
Super Admin on port 8000. Leave the two servers running. The Windows browser can
use both. If a server is already running, skip its startup command.

From the project root, start the issuer with `python3 start.py`. To create a fresh
WSL preview, run the following in another terminal. Run the build line only once
per new preview directory. On later starts run just the last line.

```sh
python3 windows/build.py --linux-stage "$HOME/tailor-shop-preview"
.venv/bin/python "$HOME/tailor-shop-preview/app/customer.pyc" --port 8099
```

Use a test shop in Admin. Confirm the business and the customer's 64-character
device code, save the plan and expiry, then select **Issue license → Download license**.
Return just the downloaded `.thlicense` to that customer. The customer app checks
its signature, device and dates locally. Issuing the file does not report whether
the customer has activated it.

## Test on a separate Windows computer with Python

Run `python3 windows/build.py --customer-zip` on the build computer. The output
is `dist/TailorHub-Customer-Test.zip`. Only share the original blank ZIP with a
tester. It includes the public key, project bytecode and Windows dependencies.
Keep the source ZIP, signing key and the entire issuer project private.

On a test PC with standard CPython 3.14 x64 and the Windows Python launcher,
extract all files and open PowerShell beside `START-HERE.txt`. Run
`py -3.14 -B .\app\customer.pyc`. The test shop opens at
**http://127.0.0.1:8077/** and stores its own database in the adjacent `data`
folder. Request a new license for the code displayed on this PC. The WSL
preview uses a different device ID. Keep the customer database private.

The ZIP has no installer. Some third-party native Python extensions are
unsigned and Windows may block them. If that happens, stop the test and use
the WSL browser preview. Leave Windows protection enabled.

## If Windows Smart App Control blocks installation

Keep Smart App Control enabled. Microsoft provides no per-app exception in its
[Smart App Control FAQ](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions).
To identify the blocked file, open **Event Viewer → Applications and Services Logs
→ Microsoft → Windows → CodeIntegrity → Operational** and check event **3077**.
Compare the file name and SHA-256 flat hash with the release you tested.

For a customer release, use a trusted Windows Authenticode code-signing identity.
The Tailor Hub shop license key (`.licenses/signing.pem`) is only for issuing
`.thlicense` files. Keep it private. See Microsoft's
[signing guidance](https://learn.microsoft.com/en-us/windows/security/application-security/application-control/smart-app-control).

1. Verify the publisher signatures of bundled dependencies. Sign the project's
   native modules and address any unsigned executable dependencies before packaging.
2. Include a signed uninstaller, sign the final installer and verify the signatures.
   Recalculate the published SHA-256 checksum after signing.
3. Test install, activation, upgrade and uninstall on a Windows PC with Smart App
   Control enabled. The Linux preview below tests the app separately from Windows
   installation. It has a separate database and uses the Linux device code.

## Install and update

1. Run the installer using the account that will run the shop. Start **Tailor Hub**
   from the desktop or Start menu and keep its console open.
2. Send the device ID from the local browser to the license issuer. Import the
   returned `.thlicense` file and set up the owner. Stop the server with Ctrl+C.
3. Before updating, stop the server and back up the entire
   `%LOCALAPPDATA%\TailorHub\data` folder. Run the newer installer with the same
   Windows account. The next launch applies database migrations.
4. Uninstall through Windows Settings. Both updates and uninstall preserve
   the data folder. A reinstall under the same account reuses it.

The installer replaces only the program in `%LOCALAPPDATA%\TailorHub\app`.
If an interrupted setup leaves an `app.old` or `app.new` folder, stop the server,
back up `data`, and move those leftover program folders out of `TailorHub` before
reinstalling. Do not restore old program files against a migrated database.

## Rebuild from the project root

Use x86-64 Ubuntu 26.04 or WSL with Python 3.14, `libpython3.14-dev`, `curl`,
`dpkg-deb` and the project's pinned wheels. Keep your existing public verification
key in `config/customer_key.py` so issued licenses remain valid.

```sh
python3 windows/build.py --cache /tmp/tailor-win-build
```

The first build downloads checksum-pinned tool packages and the official
[Python 3.14.11 embeddable runtime](https://www.python.org/downloads/release/python-31411/).
Use a persistent private cache to rebuild offline later. The build extracts
tools into temporary folders, checks Python bytecode compatibility and Windows
architecture, compiles the installer, then compares every extracted application
file with its staged SHA-256 digest. It prints the installer checksum on success.

To exercise just the customer code on Linux with the project's virtual environment,
choose a fresh staging folder and run the following from the project root.

```sh
python3 windows/build.py --linux-stage /tmp/tailor-smoke
.venv/bin/python /tmp/tailor-smoke/app/customer.pyc --port 8099
```

Check that the license page opens, activate with a test license and restart.
Repeat the test on Windows. Check desktop and Start menu shortcuts, upgrade,
uninstall and reinstall while confirming existing shop records remain available.

## Adding features

- Add new customer modules to `MODULES` in `windows/build.py`. Numbered shop
  migrations, customer templates, compiled translation catalogs and supported
  static assets are copied on each rebuild. Add new asset patterns as needed.
- Keep `requirements.txt`, `wheels/` and `windows/wheels.sha256` in sync. Use
  pure Python or compatible x64 Windows wheels. Verify their published hashes.
- Build and deliver a new installer for each update. The customer receives
  native Windows extensions for licensing, account checks and limits, and
  Python bytecode for other project modules. Templates, browser assets and
  third-party packages remain readable. Compiled code can still be analyzed or
  modified by someone controlling the computer. Keep signing keys private.
