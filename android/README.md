# MEKES for Android

MEKES 1.2 opens [the welcome page](https://mekes.ltbdev.com/) in Android WebView.
Visitors can explore the website before registering. Signed-in users go straight
to their dashboard. The app needs internet access. Shop
data, access checks and AI processing stay on the server. It does not connect
to a Windows installation or include a local database.

## Install on a phone

1. Copy `dist/MEKES.apk` to an Android 8.0 or newer device. Open the APK from Files.
2. Tap **Install**. If prompted, follow [Android’s instructions for installing from a trusted source](https://developer.android.com/studio/publish#publishing-unknown).
   You can switch that permission off for Files afterwards. Keep Play Protect on.
3. Open **MEKES** while signed out. Check the welcome page and language switch.
   Tap **Sign in**, then press Back to return to the welcome page.
4. Tap **Contact us**. Open a configured option and return with Back. Check the
   privacy and terms pages in both languages and return to the welcome page.
5. Sign in and open your dashboard. After signing out, press Back and check that
   the welcome page opens without showing any private shop data.

You can install 1.2 over 1.0 or 1.1 using **Update**. The welcome page and contact
details come from the website once the matching web update is deployed. Update
the APK to 1.2 for Telegram, WhatsApp and email support.

## Contact options

Set the public contact details in Super Admin. Changes appear when the welcome
page reloads. Only a tap on a supported MEKES link can open another app.

- **Call** opens the phone dialer. Tap the call button there to place the call.
- **Email** opens a draft addressed to the public support address. Review and
  send the message in your email app.
- **Telegram** and **WhatsApp** try their installed apps, including WhatsApp
  Business. If unavailable, Android can open the same HTTPS link in a browser.

MEKES shows a message in Amharic or English if no app can handle the link.
The WebView stays on MEKES. It accepts external contact destinations only for
phone numbers, individual email addresses, `https://t.me/<username>` and
`https://wa.me/<international-number>` without extra parameters.

## Build from Linux or WSL

Run this command from the repository root.

```sh
python3 android/build.py
```

This workspace has a local JDK and SDK under `~/.cache/mekes-android`. On another
computer set `JAVA_HOME` to JDK 17 and `ANDROID_HOME` to an Android SDK with
`platforms;android-36` and `build-tools;36.0.0` installed. The script tests the
contact links, compiles the client, signs it, verifies the package and writes `dist/MEKES.apk` and
`dist/MEKES.apk.sha256`.

Keep a private backup of the keystore and password in `~/.local/share/mekes-android/`.
The first build creates these files. Keep them out of Git and distribute only
the APK. For an [update to an existing installation](https://developer.android.com/studio/publish/app-signing),
reuse those files and increment `android:versionCode` in `AndroidManifest.xml`.
Changes to the hosted shop pages appear without rebuilding the APK.
