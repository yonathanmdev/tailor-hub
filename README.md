# Tailor Hub

Tailor Hub ሱቆችን፣ ቅርንጫፎችን፣ ተጠቃሚዎችን፣ ደንበኞችን፣ ልኬቶችንና ትዕዛዞችን ለማስተዳደር ያገለግላል። መረጃው ፕሮግራሙን በሚያስኬደው ኮምፒውተር ላይ ይቀመጣል።

**Super Admin and developer copy** — Run the project here to manage shops and issue licenses. Keep the project folder and the source ZIP private. For Windows customers, see [subscriptions and offline licensing](#3-subscription-plans-and-offline-licensing).

## 1. Start on your computer

Use Python 3.11–3.14 with venv and pip available. This project was tested on Python 3.14. The bundled crypto wheels support x64 Windows and x86-64 Linux with glibc. Other platforms need their matching pycryptodomex wheel in `wheels/`. If you have the developer ZIP, extract it first. Open a terminal in the folder containing `manage.py`.

On Linux or a prepared macOS system run

```bash
python3 start.py
```

On Windows run

```powershell
py -3 start.py
```

Open **http://127.0.0.1:8000/**. Choose **Try the demo** to explore without an account, **Start a 30-day free trial** to create an account for your shop, or **Sign in** to return to work. To stop the server, press **Ctrl+C**. The same command starts it again. If the port is busy, use `python3 start.py --port 8001` and open the printed address.

The launcher creates `.venv` if needed, installs the packages from `wheels/` without contacting a package index, applies Django migrations, and runs Waitress. WhiteNoise serves local CSS, fonts, icons, and JavaScript. Use `python3 start.py --setup` to install without starting the server.

### English ↔ አማርኛ

ገጹን በአማርኛ ለማየት **አማርኛ** የሚለውን ቁልፍ ይጫኑ። ወደ እንግሊዝኛ ለመመለስ **English** ይጫኑ።

MEKES opens in Amharic on the first visit. Use the language button at the top of the page to switch to English. It reloads the same page, so switch before filling out a form. The browser remembers the choice for one year, including after sign-out.

Saved shop names, branch names, and personal details stay as entered. Super Admin pages always use English. The Amharic language pack and Noto Sans Ethiopic font are bundled for offline use.

## 2. Register and manage a shop

### Try MEKES · መቀስን ይሞክሩ

**ያለ ምዝገባ ይሞክሩ** የሚለውን ይጫኑ። በማሳያ ሱቁ ውስጥ የሰላምን ልብስ **አስረክብ** ብለው የዛሬው ገቢ እንዴት እንደሚጨምር ይመልከቱ። ለሱቅዎ መለያ ለመክፈት **ለ30 ቀናት በነፃ ይጀምሩ** ይምረጡ። የሙከራ ጊዜው ሲያልቅ መረጃዎ ተጠብቆ ይቆያል። ሥራዎን ለመቀጠል የደንበኝነት ጥያቄ ያቅርቡ።

- **Demo** (`/demo/`). Explore fictional measurements, orders, deposits and pickups. Confirm Selam’s pickup to see today’s receipts change from 2,100 to 4,100 ETB. The demo answers five basic questions per browser per day without running Qwen. Signed cookies keep samples separate from shop records. Reset the samples manually or leave the demo idle for 30 minutes. Resetting orders keeps the daily question count.
- **Free trial** (`/trial/`). Registration signs the owner in immediately. The shop starts empty with one branch and up to 20 assistant questions per shop per day. Registration day counts as day one. The owner sees the last day in MEKES, with a highlighted reminder during the final three days.
- **Subscription**. Select **Request a subscription** and enter the shop phone number. After expiry, the owner can enter their credentials on **Sign in** and submit a request within 10 minutes. Shop data stays saved and access pauses until activation. The request sends no payment. In **Super Admin → Upgrade requests**, contact the owner, confirm payment, open the shop, clear **Free trial**, choose the plan and expiry, then save. The owner signs back in with the same account.

The [Android app](android/README.md) opens the hosted welcome page for guests and the dashboard for signed-in users. Deploy the matching web release and apply migrations to enable the new pages. Install Android 1.2 or later to open Telegram, WhatsApp and email from the app. The installed Windows edition still requires an offline license.

### Public contact details · ያግኙን

በ**Super Admin → Public contact details** ውስጥ ለሕዝብ ይፋ ማድረግ የሚፈልጉትን የስልክ ቁጥር፣ የTelegram ተጠቃሚ ስም፣ የWhatsApp ቁጥር ወይም ኢሜይል ያስገቡ። **Save contact details** ይጫኑ። ጎብኚዎች **ያግኙን** ሲጫኑ ያስገቡትን አድራሻ ያያሉ። አንዱን አማራጭ ለመደበቅ መስኩን ባዶ አድርገው ያስቀምጡ።

1. Sign in to Super Admin on the server that hosts the public website. Open **Public contact details** (`/admin/public-contact/`). These settings apply to MEKES as a whole. Shop phone numbers, recovery contacts and private email settings stay separate.
2. Fill only the channels you want to publish. Use a Telegram username with or without `@`. For WhatsApp, use an Ethiopian mobile number starting with `09` or `07`, or include the international country code.
3. Choose **Save contact details**. Open the homepage in a signed-out browser and select **Contact us**. Changes take effect on page reload. Clear a field to hide its link. Clearing all fields hides the contact section and its navigation links.
4. Review the English and Amharic privacy policy (`/privacy/`) and terms of use (`/terms/`) against your actual operations before publishing. Both pages remain available even if all contact fields are empty.

### Landing page visibility and feedback · የመነሻ ገጽ ቅንብሮች

የሱቆች፣ የቅርንጫፎችና የተጠቃሚዎች ብዛት እንዲሁም የጸደቁ አስተያየቶች መጀመሪያ ላይ ለሕዝብ አይታዩም። በ**Super Admin** መነሻ ገጽ ላይ ሁሉንም በአንድ ጊዜ ለማሳየት **Publish counts and feedback** ይጫኑ። መልሰው ለመደበቅ **Hide counts and feedback** ይጫኑ። ተጠቃሚዎች በ**የግል መረጃዬ → አስተያየት** በኩል አስተያየት መላክና ለሕዝብ እንዲታይ መፍቀድ ይችላሉ።

- **Landing page visibility.** The three counts and approved feedback stay hidden by default. Preview them privately under **Landing page** on the **Super Admin dashboard** (`/admin/`). Select **Publish counts and feedback** to show them together or **Hide counts and feedback** to remove them from the next page load. Hiding them keeps your approvals.
- **Counts.** Totals include active shops with current access, including unexpired trials, their branches and their active user accounts. Super Admin accounts and fictional demo records are excluded.
- **Collect feedback.** Owners and staff can submit one comment each from **My profile → Feedback**. It starts private. Users may allow publication and choose a display name or leave it blank. They can edit their comment, withdraw permission or delete it.
- **Review and publish.** Open **Super Admin → Feedback awaiting review**. Check the comment and public name, select **Approved** and save. The homepage shows up to six recent, eligible comments only after you select **Publish counts and feedback** on the dashboard. Edits require fresh approval. The visitor sees only the comment and the chosen credit, which defaults to “MEKES user”.

### Register with approval

1. The homepage and sign-in page offer a free trial for new accounts. For registration with manual approval, the administrator can share the direct `/register/` link. Enter your shop name, first branch, full name, username, and password. Select **Submit for approval**. The shop starts as **Pending**. After the Super Admin approves it, sign in as the owner. There is no default password.
2. Once signed in, use **Branches → Add branch** to create a location. Click an existing branch to edit its name, address, or phone number.
3. Use **Team → Add member** to create a staff login for a branch. Select the member to move them, change their name, reset their password, or deactivate their account.
4. Use **Shop** to edit business details. Click your initial to open **My profile** and change your own password.

**Owner** manages the whole shop. **Staff** can work with customers at their own branch and manage their own profile. A staff login belongs to one branch. Usernames are unique across this installation and sign-in is case-sensitive. Branch names are unique within a shop. To register a separate business, sign out and use a different username.

### Password recovery · የተረሳ የይለፍ ቃል መቀየሪያ

**አስቀድመው ያዘጋጁ።** ወደ መለያዎ ከገቡ በኋላ **የግል መረጃዬ → የተረሳ የይለፍ ቃል መቀየሪያ** ይክፈቱ። የግል ኢሜይልዎን ወይም የሞባይል ቁጥርዎንና የአሁኑን የይለፍ ቃል ያስገቡ። የደረሰዎትን ኮድ በማስገባት ያረጋግጡ። ሁለቱንም ለመጠቀም እያንዳንዱን ለየብቻ ያረጋግጡ።

**የይለፍ ቃልዎን ሲረሱ** በመግቢያ ገጹ ላይ **የይለፍ ቃልዎን ረሱ?** ይጫኑ። የተጠቃሚ ስምዎን ያስገቡ፣ SMS ወይም ኢሜይል ይምረጡ። ባለ 6 አሃዝ ኮዱን በዚያው አሳሽ ያስገቡ፣ በ10 ደቂቃ ውስጥ አዲስ የይለፍ ቃል ያዘጋጁና በአዲሱ ይግቡ። ኮዱን ለማንም አይስጡ።

1. The operator can [enable one or both delivery methods](#configure-recovery-delivery). Sign in as an owner or staff member and open **My profile → Password recovery**. Verify each private email address or Ethiopian mobile number with your current password and the code sent to it. Phone numbers can start with `09`, `07`, `251` or `+251`. You can replace or remove a contact here. Your existing contact remains active until the replacement is verified.
2. On **Sign in → Forgot password?**, enter your case-sensitive username and choose a verified method. Use the same browser to enter the code and set a new password. The page gives the same instructions for unknown, blocked and eligible accounts. Only personal contacts verified through the profile receive codes. The shop, branch, customer and Admin email fields are separate.
3. Complete the reset within **10 minutes**. Each code allows **5 attempts**. A fresh code replaces the previous one. Wait **60 seconds** between requests. In a rolling **15 minutes**, each account across both methods and each destination can receive up to **3** reset codes. The server counts up to **10** requests per source IP, including unknown usernames and contact verification. Profile verification has a separate 3-code allowance per method and destination. Rate limits leave normal sign-in available.
4. A successful reset signs out other sessions. Shop approval, active account, subscription and device license checks still apply. Super Admin uses the local recovery command below. When staff leave, deactivate their account and create a new one for the next employee. A routine password change preserves the employee's recovery contacts.
5. Without connectivity or a verified contact, staff can ask the owner to use **Team → member → Reset password**. Owners should contact their administrator. In the developer installation, [use the local password command](#6-development-and-recovery) if you are already locked out.

### Configure recovery delivery

**አንድ ጊዜ ብቻ ያዘጋጁ** — ከ`start.py` ጎን ያለውን `.env` ይክፈቱ። ፋይሉ ከሌለ [`.env.example`](.env.example) ቀድተው `.env` ብለው ያስቀምጡ። የሚልከውን የGmail አድራሻ በ`TAILOR_EMAIL_FROM=` እና በ`TAILOR_EMAIL_USER=` ላይ ይጻፉ። ከ`TAILOR_EMAIL_PASSWORD=` ቀጥሎ የGmail App Password፣ ከ`SMS_API_KEY=` ቀጥሎ የSMS Ethiopia ቁልፍ ያስገቡ። ፋይሉን ያስቀምጡ፣ ሰርቨሩን በ**Ctrl+C** ያቁሙና በአዲስ Terminal ውስጥ `python3 start.py` ያስኪዱ። የግል `.env` ፋይሉን ለማንም አያጋሩ።

1. On the server, open `.env` beside `start.py`. On a fresh installation, copy [`.env.example`](.env.example) to `.env` first. On Linux, run `chmod 600 .env` so only your account can read and edit the file. The Windows customer edition reads its own `%LOCALAPPDATA%\TailorHub\data\.env`.
2. For Gmail, put the sending address in both `TAILOR_EMAIL_FROM` and `TAILOR_EMAIL_USER`. Paste the sender's 16-character [Google App Password](https://support.google.com/accounts/answer/185833) after `TAILOR_EMAIL_PASSWORD=`. Spaces between groups are accepted. The template uses `smtp.gmail.com` with `TAILOR_EMAIL_PORT=465` and `TAILOR_EMAIL_SSL=1`. For STARTTLS, change both to port `587` and SSL `0`.
3. For SMS, paste the provider key after `SMS_API_KEY=`. Leave a method's password or key blank to skip it. Each line holds one literal value. Put comments on separate lines.
4. Save the file and restart with `python3 start.py` (Windows developer copy uses `py -3 start.py`). Restart after any change to `.env`. The optional `--gmail` prompt overrides the saved Gmail settings for one run and leaves the file unchanged.

Tailor Hub reads saved email and SMS settings only from `.env`. Old shell exports cannot override the file or fill in missing keys. If you used `export` in an older version, closing that terminal clears the temporary values from that shell. No shell setup is needed on restart.

The file holds plain text. Keep it private and use separate credentials for each installation. Only delivery requires a connection to the provider. Other features stay available offline.

**Check the first account** — Open **Super Admin → Shop password recovery**. “Email settings loaded” confirms the server received the settings. For an existing shop, check that it is active and within its subscription period. If it has no login, use **Users → Add user** and choose its branch. Select **Is owner** for an owner. For a new shop use **Register shop with owner**.

In a private window open the shop sign-in page, sign in as that owner and select **Verify your email** on Overview. Enter the recipient address and the owner's current Tailor Hub password. Confirm the code from that inbox. Sign out and test **Forgot password?** using the owner's username. Staff follow the same verification steps with their own logins.

In **Add email**, enter the user's own email address and their current Tailor Hub password. Keep the sender's App Password on the server. A delivery failure leaves the address unverified. The page shows the reason when available and counts down to the next permitted attempt. Failed delivery attempts count toward the sending limits. A retry during the 60-second cooldown counts toward the IP limit and leaves the original cooldown unchanged.

If a verification email fails, the terminal warning shows the stage, port, encryption mode and elapsed time. Tailor Hub allows 20 seconds per SMTP socket operation. It can reconnect once if the connection drops before submission. Once submission begins, it never resends automatically. Wait for the countdown before requesting a fresh code.

The public reset form keeps the same response for all usernames. Neither the sender's Gmail address nor a Super Admin email automatically enrolls a shop user. Each installation uses its own database, so verify the address on the same server where the user signs in.

| Method | Settings |
| --- | --- |
| SMS Ethiopia | Set `SMS_API_KEY`. `SMS_API_URL` defaults to `https://smsethiopia.et/api/sms/send`. If your provider console uses `https://smsethiopia.com/api/sms/send`, set that URL explicitly. |
| Email | Set `TAILOR_EMAIL_HOST` and `TAILOR_EMAIL_FROM`. For authenticated SMTP also set `TAILOR_EMAIL_USER` and `TAILOR_EMAIL_PASSWORD`. STARTTLS uses port 587 by default. Set `TAILOR_EMAIL_SSL=1` for implicit TLS on port 465. `TAILOR_EMAIL_PORT` overrides the port. |

The [SMS Ethiopia request example](https://smsethiopia.com/) uses an HTTPS POST with the API key in the `KEY` header and a JSON body such as `{"msisdn":"251911234567","text":"..."}`. Tailor Hub accepts the two endpoints above and follows no redirects. It expects a successful HTTP response with JSON `status` set to `success` or `sent` set to `true`. Check the endpoint in your provider console if delivery fails.

Test delivery by verifying your own contact in **My profile**. Use HTTPS for remote access. A reverse proxy should set the server's client address from trusted connection information. Tailor Hub counts `REMOTE_ADDR` and ignores client-supplied forwarding headers. See the [OWASP password recovery guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html) for the rationale behind single-use codes, throttling and uniform responses.

### Customers · ደንበኞች

**ደንበኞች → ደንበኛ ይመዝግቡ** ይምረጡ። ሙሉ ስም ያስገቡ። ስልክ ቁጥር፣ አድራሻና ማስታወሻ መጨመር ይችላሉ። ሠራተኛው በራሱ ቅርንጫፍ ይመዘግባል። ባለቤቱ ከሱቁ ቅርንጫፎች መምረጥ ይችላል።

- Open **Customers → Add customer**. Only the full name and branch are required. A family can share a phone number. Customers have no login and use no subscription seats.
- Search by name or phone. Spaces and dashes in phone numbers are ignored. A search for `0911 234 567` also finds `+251 911 234 567`. Select a customer to view details, tap the number to call, or choose **Edit customer**.
- Owners can filter the directory by branch and change a customer's branch within their shop. Staff can register, view and edit active customers only at their own branch. The Super Admin site manages shops and accounts and does not list customer records.
- Owners can select **Archive customer → Confirm archive** to hide a record from staff. To bring it back, open **Customers → Archived**, select the customer and choose **Restore customer**. Archiving preserves the UUID and the record.

### Measurements · ልኬቶች

**ደንበኞች → የደንበኛው ስም → ልኬት ይመዝግቡ** ይምረጡ። የልብሱን ዓይነት ሲመርጡ ተዛማጅ መስኮች ይታያሉ። የልኬት መስክ ሲነኩ ስዕሉ የልኬቱን ቦታ ያሳያል። የልብሱን አቀማመጥ መምረጥና የራስዎን ልኬት መጨመር ይችላሉ። ሴንቲሜትርና ኢንች ሲቀያይሩ ልኬቶቹ በራሳቸው ይቀየራሉ።

**ሱቅ → የልኬት ሰንጠረዦች → መጠን ይጨምሩ** የሚለውን በመጠቀም ባለቤቱ ለእያንዳንዱ የልብስ ዓይነት ከS እስከ XXL ያሉትን መጠኖች ይመዘግባል። ሠራተኞች በደንበኛው ልኬት ገጽ ላይ መጠኑን መርጠው የተሞሉትን ልኬቶች ማስተካከል ይችላሉ።

1. Open **Customers → customer name → Add measurements**. Choose a garment, today or an earlier date, and centimetres or inches. Optionally record a slim, regular or loose fit. This describes the customer's preference and leaves the numbers unchanged.
2. Choose **Standard size** to fill matching fields from the shop's chart. You can adjust the numbers before saving. Owners manage S, M, L, XL and XXL separately for each garment in **Shop → Size charts → Add size**. All branches of that shop can use the saved sizes. Each shop supplies its own values. Updating or deleting a size leaves saved fittings unchanged.
3. Select a field or use **How to measure** to see the tape position. **Show all fields** reveals the rest of the 18 built-in measurements. Previously entered values stay visible when you change garments. **Add custom measurement** records a named value such as pocket width. Enter at least one measurement from 0.01 to 999.99 with up to two decimal places.
4. Changing the unit converts all entered measurements, including custom ones. Converted values round to two decimal places. If a value would fall outside the range, the form keeps the previous unit. With JavaScript disabled, all fields are shown, **Apply size** previews a chart, and you must enter values in the chosen unit yourself.
5. The customer page lists fittings newest first. **Edit** corrects an existing record. **Copy as new** keeps the garment, fit, standard size, unit and measurements, with today's date and blank notes.
6. Owners and staff can record and correct measurements for customers they can access. The history follows the customer between branches. Only owners can archive and restore measurements. Archived customers have read-only history until restored.

### Orders · ትዕዛዞች

**ትዕዛዞች → አዲስ ትዕዛዝ → ደንበኛ ይምረጡ** ይጫኑ። ከደንበኛው ወይም ከልኬቱ ገጽ ላይም ትዕዛዝ መጀመር ይችላሉ። የልብስ ዓይነት፣ ቀንና ብዛት ያስገቡ። የአንዱን ዋጋ በብር ሲሞሉ ጠቅላላ ዋጋው ይሰላል።

1. Open **Orders → New order** and select an active customer. You can also start from a customer or a fitting. Starting from a fitting selects the garment and measurements for you.
2. Record one garment type per order, the order date (today or earlier) and a quantity of 1–999. Fabric, colour, notes, measurements and unit price are optional. The total is quantity × unit price in Ethiopian birr. A blank price means the quote is pending. Zero is a valid price.
3. Choose a garment to see only that customer's matching measurements. Changing the garment clears an incompatible selection. Without JavaScript, press **Show measurements for this garment** after choosing a garment. You can save an order without measurements.
   The order saves the standard size, fit, built-in and custom measurements, date, unit and fitting notes. Changes to the original fitting, including archiving, leave this copy available for the original garment. To replace it, edit the order and select a different fitting. **No measurements** removes the copy when you save.
4. Search by the generated **TH-** number, customer name or phone. Staff can view, create and edit active orders in their branch. Orders follow the customer when they move branches. Owners can filter by branch and archive or restore an order. Orders of archived customers stay read-only for owners and hidden from staff.

### Finance and deposits · ፋይናንስና ቀብድ

**ትዕዛዞች → አዲስ ትዕዛዝ** ላይ ብዛት፣ የአንዱን ዋጋና ቀብድ ያስገቡ። ተጨማሪ ቀብድ ሲቀበሉ ትዕዛዙን ከፍተው የቀብዱን ድምር ያስገቡ። ድምሩ በትዕዛዙ ቀን ይቆጠራል። ደንበኛው ልብሱን ሲወስድ **የሥራ ሂደቱን ያዘምኑ → የተሰጠ** ይምረጡ። ቀሪ ክፍያው በዚያው ቀን ይቆጠራል። **ለማስረከብ ዝግጁ** ሲሉ ቀሪው እንደተከፈለ አይቆጠርም።

የሱቅ ባለቤቱ **መነሻ ገጽ → ፋይናንስ → ሪፖርት ይመልከቱ** ላይ በቅርንጫፍና በጊዜ ማጣራት ይችላል። የትዕዛዞች ብዛት፣ ጠቅላላ ዋጋና ቀሪ ሂሳብ በትዕዛዙ ቀን ይታያሉ። የተሰጡ ትዕዛዞች ሙሉ ዋጋ ደንበኛው ልብሱን በወሰደበት ቀን ይታያል። ሪፖርቱ ማኅደር የገቡ ትዕዛዞችን ያካትታል። የተሰረዙ ትዕዛዞችን አይቆጥርም።

1. Owners and staff can enter the **Deposit (ETB)** when creating or editing an accessible order. Enter the cumulative deposit received. Leaving it blank records zero. The deposit cannot exceed the order total. Existing orders start with zero deposit, so enter any previous advances on open orders.
2. Tailor Hub counts the cumulative deposit on the order date, including any later edits. When the customer collects the garment, select **Delivered**. The report counts the remaining payment (order value minus deposit) on the day you mark it delivered. **Ready** and the scheduled pickup date do not trigger payment. Reopening removes the final payment and restores the balance. Until you set a price, only the deposit counts and the balance remains unknown.
3. Owners can open **Overview → Finance → View report** or **Orders → Finance**. Filter by the customer's current branch, period or order state. The report covers all matching pages, includes archived orders and excludes cancelled orders. Order counts, order values and current outstanding balances use the order date. Delivered sales show the full value of priced orders collected during the period.

### Finance assistant · የፋይናንስ ረዳት

ባለቤቱ **መነሻ ገጽ → ፋይናንስ → የፋይናንስ ረዳት** ላይ ቅርንጫፍና ጊዜ መርጦ «ማን ቀሪ ሂሳብ አለበት?» ወይም «በዚህ ወር ቀብድ ስንት ተከፈለ?» ብሎ መጠየቅ ይችላል። ሂሳቡን ለማረጋገጥ ከመልሱ ሥር ያለውን የሪፖርት አገናኝ ይጫኑ። ረዳቱ ያለ ኢንተርኔት ይሠራል።

«ዛሬ ስንት ሰራው?» ወይም «zare sint seraw» ብለው በቀጥታ ይጻፉ። መልሱ የዛሬን ቀብድና ዛሬ ልብሳቸውን ከወሰዱ ደንበኞች የተቀበሉትን ቀሪ ክፍያ ይደምራል። ለምሳሌ ደንበኛው ትናንት የ3,000 ብር ልብስ አዝዞ 1,000 ብር ቀብድ ቢሰጥና ዛሬ ልብሱን ቢወስድ፣ የትናንት ገቢ 1,000 ብር፣ የዛሬ ገቢ 2,000 ብር ይሆናል። ወጪ ስለማይመዘገብ ረዳቱ የተጣራ ትርፍን አያሰላም። የቋንቋ ሞዴሉ ሲጫን ከጥያቄው መጻፊያ ሥር **Qwen3.5** ይታያል።

Owners can open **Overview → Finance → Finance assistant** or use the button on the report. Type a question in English, Amharic or Amharic written in Latin letters. Choose a branch with the filter or include its exact name in your question. **Quick reports** offers optional shortcuts. Use the link below the answer to check the figures in the report.

- Try “What are this week's orders worth?”, “How much have customers paid?” or “Who owes me?” The last question shows up to five customers with the largest combined unpaid balances. The report includes all orders with money due.
- “How much did I make today?” adds today's deposits and final payments. For a 3,000 ETB order with a 1,000 ETB deposit yesterday and pickup today, yesterday's receipts include 1,000 ETB and today's include 2,000 ETB. Today's delivered sales include the full 3,000 ETB. If both payments happen on the same day, receipts total 3,000 ETB. Tailor Hub does not track expenses, so the assistant cannot calculate net profit.
- The average order value includes zero-priced orders and skips orders still awaiting a price. Ask for “Financial summary” to see the main figures together.
- The period in a question takes precedence over the selected period. Use today, yesterday, this week, last week, this month, last month or all time. Weeks start on Monday. Months follow the Ethiopian calendar.

#### Install the local language model once

In a fresh developer installation, run `python3 setup_finance_ai.py` from the project folder on x64 Linux or `py -3 setup_finance_ai.py` on x64 Windows. This downloads about 560 MB once and checks both files before installing [Qwen3.5 0.8B Q4_K_M](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF) and [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13494) in the private `.finance-ai` directory. Refresh the assistant page to check for **Qwen3.5**. No API key or internet connection is needed to ask questions.

The model runs on the computer hosting Tailor Hub. It reads the typed question and returns a report category. Django applies the date and branch filters, checks access and calculates the figures. Review the report label and date shown with each answer, especially for informal wording. The small model can misunderstand a question. **Basic mode** uses the built-in phrase matcher if the model is absent, busy or unavailable, or when a clear phrase corrects the model. The app keeps no question history.

For the Windows customer installation, run `& "$env:LOCALAPPDATA\TailorHub\app\python.exe" "$env:LOCALAPPDATA\TailorHub\app\setup_finance_ai.pyc"` in PowerShell. This installs the model under `data\.finance-ai`. For a cPanel installation that permits running local CPU programs, run `python config/setup_finance_ai.py` from the private app directory. For automatic deployments use `--directory /absolute/path/to/the/original/app/.finance-ai` and deploy with the updated `auto_deploy.py` to share it across releases. The large model is separate from the installer and ZIP files.

For an offline setup, pass `--from-dir PATH` with the matching files named `model.gguf` and `runtime.tar.gz` on Linux or `runtime.zip` on Windows. The exact download URLs and checksums are in `setup_finance_ai.py`. Keep Windows security protections enabled if an executable is blocked. The basic reports continue to work independently.

### Fitting and pickup · የልብስ ሙከራና ቀጠሮ

**ትዕዛዞች → አዲስ ትዕዛዝ** ሲከፍቱ ወይም ትዕዛዝ ሲያስተካክሉ ሦስት የቀን መስኮች ያገኛሉ።

- **የትዕዛዝ ቀን** ደንበኛው ልብሱን ያዘዘበት ቀን ነው።
- **የልብስ ሙከራ ቀን** ደንበኛው ልብሱን ለብሶ የሚሞክርበት ቀን ነው። ከፈለጉ የሙከራ ሰዓት ይጨምሩ። ሙከራ ከሌለ ሁለቱንም ባዶ ይተዉ።
- **የቀጠሮ ቀን** ደንበኛው የተጠናቀቀውን ልብስ ለመውሰድ የሚመጣበት ቀን ነው። ሙከራ ካለ ቀጠሮው በሙከራው ቀን ወይም ከዚያ በኋላ ሊሆን ይችላል።

የሙከራ ቀኑን ከዛሬ እስከ 30 ቀን ወደኋላ መመዝገብ ይችላሉ። የሙከራ ቀንም ሆነ የቀጠሮ ቀን ከትዕዛዙ ቀን መቅደም አይችልም። ቀኑን ከኢትዮጵያ የቀን መቁጠሪያ ይምረጡ ወይም በቀን/ወር/ዓመት ይጻፉ። ለምሳሌ መስከረም 1 ቀን 2016 ዓ.ም. ለማስገባት `01/01/2016` ይጻፉ።

**ትዕዛዞች → መርሐ ግብር** ውስጥ የዛሬን፣ የሚመጡትንና ያለፉትን የልብስ ሙከራዎችና ቀጠሮዎች ይመልከቱ። በቀን ማጣራትና ትዕዛዙን መክፈት ይችላሉ። ባለቤቱ በቅርንጫፍም ማጣራት ይችላል።

1. **Order date** is when the customer placed the order. **Fitting date** is when they try on the garment. **Pickup date** is when they plan to collect the finished garment. Both scheduled dates are optional and must fall on or after the order date. If you enter both, pickup can be the same day as the fitting or later.
   **Fitting time** is optional and requires a fitting date. Times use Addis Ababa local time and appear in the schedule as `HH:MM`. New or rescheduled fittings can be today, any future day, or up to 30 calendar days in the past. Older fittings stay in the schedule history. You can edit the order while keeping the original date.
2. The dashboard shows today's counts. **Orders → Schedule** lists upcoming events starting today. Choose **Today**, **Past** or a specific date. Open an entry to see the order. Owners can filter by branch. Staff see their branch only. Archiving either the order or the customer hides its events.
3. All date fields, including measurements and Super Admin subscription expiry, use the Ethiopian calendar. Select a date or type `DD/MM/YYYY` even without JavaScript. Both languages display Ethiopian dates. Database dates, measurement snapshots and signed license dates remain Gregorian. For example, entering `01/01/2016` E.C. stores `2023-09-12`.

### Order Status Tracking · የትዕዛዝ ሂደት ክትትል

**ትዕዛዞች → የትዕዛዙ ቁጥር → የሥራ ሂደቱን ያዘምኑ** ይክፈቱ። የሥራ ደረጃውን ይምረጡ፣ ካስፈለገ ማስታወሻ ያክሉና **ለውጦችን ያስቀምጡ** ይጫኑ። ባለቤቱ ከደንበኛው ቅርንጫፍ ልብስ ሰፊ መመደብና መቀየር ይችላል። የሥራ ሂደት ታሪኩ ለውጡን ያደረገውን ሰው፣ ቀን፣ ሰዓትና ማስታወሻ ያሳያል።

1. New orders start as **Pending**. Orders from an earlier version also start as Pending. The owner can set their actual stage. The history starts when tracking begins.
2. Open an order and select **Update progress**. Staff can move from **Pending → Cutting → Sewing**, then go to **Fitting** or directly to **Ready**. From Fitting, choose **Adjustment** or Ready. Adjustments can go back for another fitting or move to Ready. From Ready, choose **Delivered** when the customer collects the garment, or return it for adjustment.
3. An owner can correct a stage, cancel or reopen an order, and assign an active team member from the customer's branch at creation or later. A branch transfer or deactivation clears any incompatible assignment. Staff can view closed orders but cannot change them. Archiving an order or its customer makes the order read-only.
4. The order history records who changed a status or assignment, when, and any note. The planned pickup date stays separate from the actual handover time. Delivered and cancelled orders leave today's and upcoming schedules. Use **Past** to view previous dates.
5. Filter **Orders** by status or tailor together with search and branch. Open a dashboard count to see the matching orders. **In progress** covers cutting, sewing, fitting and adjustment. **Due today** and **Overdue** include open orders only. **Delivered today** uses the actual handover time in Addis Ababa. The owner also sees open orders by tailor and unassigned work.

### Django Admin for the Super Admin

Super Admin ሁሉንም ሱቆች፣ ቅርንጫፎች እና ተጠቃሚዎች ማስተዳደር ይችላል። ለዚህ አካውንት ቅርንጫፍ አያስፈልግም።

After setup, open a second terminal in the project folder. Create your own Super Admin with the command for your system.

**Linux or macOS**

```bash
.venv/bin/python manage.py createsuperuser
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

Enter a unique username, full name, and password at the prompts. The password stays hidden while you type. No default Super Admin is installed. Open **http://127.0.0.1:8000/admin/** on the computer and sign in. Use a private browser window if you also have an owner session open.

Only active Django superusers with staff access can use this panel. Shop owners, employees, and accounts with just the Django staff flag cannot enter. Use **Users** to manage shop accounts. Additional Super Admins are created with the same terminal command. Keep administrative passwords off unencrypted Wi-Fi connections.

### Approve a shop or register it directly

አዲስ ሱቅ በራሱ ሲመዘገብ እስኪፈቀድለት ድረስ **Pending** ላይ ይቆያል። የመጀመሪያውን ሱቅ ለማጽደቅ ከላይ ባለው ትዕዛዝ Super Admin ፍጠር።

1. Sign in to **Admin**. Select **shops pending approval** on the home page. Check the shop name and owner username.
2. Tick the shop, choose **Approve pending shops** or **Reject pending shops** under **Action**, and press **Go**.
3. To pause an active shop, go to **Shops** and use **Suspend active shops**. To reopen it, choose **Reactivate suspended shops**. You can also open one shop, edit **Status**, and save.

To set up a business yourself, choose **Register shop with owner** on the admin home page. It creates an active shop, first branch, and owner together. You stay signed in as Super Admin. The standard **Add shop** form creates only the shop record.

| Status | Owner and staff access |
| --- | --- |
| Pending | Wait for a Super Admin to review the application. |
| Active | Sign in with an enabled account. |
| Suspended | Access stops on the next request. Sign in again after reactivation. |
| Rejected | Access is blocked. Contact the Super Admin for review. |

Owners can check the decision by entering their credentials on the sign-in page. No email or SMS is sent. Reactivating a shop keeps individually deactivated accounts disabled. The subscription upgrade keeps each existing approval status.

## 3. Subscription plans and offline licensing

**ለደንበኛ የሚሰጡት** በመጀመሪያ `dist/TailorHub-Setup.exe` ከዚያም ለኮምፒውተሩ የወጣውን `.thlicense` ፋይል ነው። `dist/tailor-hub-offline.zip` የልማት ቅጂ ነው። የፕሮጀክቱን ፎልደር፣ የልማት ቅጂውንና `.licenses/signing.pem` ለደንበኛ አያጋሩ።

### Assign limits

In **Super Admin → Shops**, select a shop and edit **Subscription**. Save the plan and optional overrides before issuing a file. A blank limit uses the plan value. A blank **Expires on** gives continuing access. Choose the expiry date in the Ethiopian calendar. Access includes the entire last day in Addis Ababa.

| Plan | Branches | Active users per shop |
| --- | ---: | ---: |
| Basic | 1 | 3 |
| Standard | 3 | 10 |
| Premium | 10 | 30 |
| Enterprise | Unlimited | Unlimited |

The first branch and all active owners count. Deactivating an account frees a seat. Restoring it requires a free seat. A branch transfer within the shop keeps the same user count. Choose limits at least as high as current usage. Existing shops keep unlimited access on upgrade until you choose their plan. New shops start on Basic.

Hosted shops receive changes on the server. Expiration stops sign-in and access through existing sessions. Changing the expiry requires a fresh login. Owners can see usage and expiry on **Overview**. These are access rules. Payments and automatic billing are outside this release.

### Activate a Windows shop

1. On the management computer, create or approve the shop. An offline-only customer needs just a shop record. Use **Shops → Add shop**, choose **Active**, set its plan, and save. A dated license is useful when selling a time-limited subscription.
2. The customer installs **TailorHub-Setup.exe** on Windows x64. Opening the desktop shortcut starts the app at **http://127.0.0.1:8077/**. The buyer sends you the 64-character **Device code** shown on the local computer.
3. In **Super Admin → Shops → Issue license**, confirm the shop and expiry, paste the device code and click **Download license**. Give the resulting `.thlicense` file to that shop. The license contains the shop name, UUID, limits, date and device code. It contains no passwords.
4. The customer chooses that file and sets up the first local branch, owner username and password. The local shop uses a separate database. Hosted accounts, usage and future records do not synchronize. Use one installation per offline business. Additional phones can connect to that server over a trusted network.
5. For a renewal, price-plan change or signed name change, save the new settings in Admin and issue a **new** file for the same shop and device. Before expiry, the owner uses **Overview → Update license** on that PC. After expiry, the activation page opens automatically. Renewals preserve the data and require sign-in again. A smaller plan must still cover all local branches and active accounts.
6. A Windows reinstall or replacement computer can change the device code. Restore the shop's backed-up data to the new installation, then issue a fresh file for that shop on the new device. An old copy can still work on its original device until its license expires.

To enable phone access from a Windows installation, stop the existing server. In PowerShell, replace the sample address with the computer's private Wi-Fi address.

```powershell
Set-Location "$env:LOCALAPPDATA\TailorHub\app"
.\python.exe -B customer.pyc --lan 192.168.1.20
```

The phone can then open **http://192.168.1.20:8077/**. Activation stays on the PC. LAN mode uses plain HTTP. Use a trusted, isolated network. Keep **data** private and back it up with the server stopped.

### Protect your issuer key and release updates

- The private Ed25519 key is `.licenses/signing.pem`. Keep a separate, protected backup. Anyone with this key can issue licenses. Losing it prevents future renewals for the distributed installer. The Django `.secret_key` has a separate purpose.
- This workspace has its own key pair. For a fresh development copy, first restore the original private key if you have existing customers. Then run `.venv/bin/python manage.py license_keys`. This creates a pair only for a new issuer or restores the matching public module in `config/customer_key.py`. Restart the management server after setup. A new issuer must rebuild the installer with the matching public key.
- The Super Admin button is the easiest way to sign a file. The terminal alternative is `.venv/bin/python manage.py issue_license SHOP_UUID DEVICE_CODE --output shop.thlicense`. Choose a new output filename for each renewal.
- The Windows installer includes the public key. License checks, device binding and account checks use native Windows modules. Other project Python modules ship as bytecode. The HTML, styles, JavaScript and dependency files remain readable. Someone who controls the PC can still copy files, reverse-engineer code, restore a backup or change the machine clock. Fully offline licenses cannot be revoked remotely. The central server is the better choice for immediate revocation and a single shared quota across locations.
- See [Windows build and upgrade instructions](windows/README.md). Rebuild and distribute the new installer with the **same key** for feature updates. Close the running program and back up `%LOCALAPPDATA%\TailorHub\data` before an update. The upgrade replaces the program and applies migrations at next launch. Existing licenses continue under the same terms.

### Future features

**የሥራ ቅደም ተከተል** — ሥራውን ስንቀጥል ምልክት ካልተደረገባቸው ውስጥ በመጀመሪያው እንጀምራለን።

- [x] 1. Customer Management
- [x] 2. Measurement Management
  - [x] Garment-specific fields, illustrated guide, custom measurements, unit conversion, shop size charts and fit preferences
- [x] 3. Order Management
  - [x] Filter the customer's measurements by the selected garment when creating or editing an order
- [x] 4. Fitting and pickup dates
  - [x] Ethiopian calendar for date entry and display, Gregorian storage, daily counts and branch schedules
- [x] 5. Order Status Tracking
  - [x] Status and assignment history, delivery alerts, branch filters, dashboard counts and tailor workloads
- [ ] 6. Notifications
  - [x] Verified SMS Ethiopia and email password recovery with request and attempt limits
  - [x] Save SMS and email delivery settings in a private `.env` file across restarts
  - [x] In-app trial reminders for owners and subscription requests in Super Admin
- [ ] 7. Payment & Expense Management
  - [x] Record order deposits, calculate balances and mark delivered orders paid in full
- [ ] 8. Dashboard & Reports
  - [x] Owner finance summary and report by branch, period and order status
  - [x] Daily receipts in the report and assistant, with deposits on the order date and final payments on pickup
  - [x] Offline Qwen language model for free-form finance questions in English and Amharic, with customer balances and links to matching orders
- [x] 9. Public demo, 30-day shop trial and Android welcome page
  - [x] Super Admin controls for public phone, Telegram, WhatsApp and email links, Android contact actions and bilingual privacy and terms pages
  - [x] One Super Admin dashboard control to publish or hide shop, branch and user counts together with approved feedback, hidden by default

ሁሉም ክፍሎች ከነባሩ Tenant (Shop)፣ Branch፣ User እና License System ጋር ተገናኝተው ይሠራሉ።

New protected Django views inherit the account, expiry and license checks. Keep queries scoped to the current shop and branch. For new customer modules, add them to the Windows build list, include migrations, then rebuild. A new quota such as a monthly order limit needs its own validation and tests. Background jobs and standalone imports should call the same policy checks explicitly. Django bulk writes skip individual model save checks, so use the validated write path for branch and account changes.

## 4. Use a phone on the same Wi-Fi

ኮምፒውተሩና ስልኩ በአንድ Wi-Fi ላይ ይሁኑ። ኢንተርኔት አያስፈልግም። ነገር ግን ኮምፒውተሩ በርቶ እና ፕሮግራሙ እየሰራ መሆን አለበት።

Stop the local server first. Find the computer's Wi-Fi IPv4 address in network settings. Replace the sample address below with that address.

```bash
python3 start.py --lan 192.168.1.20
```

Open the address printed by the launcher on your phone and computer. If you use WSL, the Linux address may be unreachable from the phone. Running the extracted project directly on Windows with `py -3 start.py --lan 192.168.1.20` is another option. Each separate installation has its own database.

**Network limits** — The default server accepts only local connections. LAN mode uses unencrypted HTTP. Anyone who can reach it can see sign-in and register a new shop. Use it only on trusted private Wi-Fi with test data. For sensitive data or public access, set up HTTPS and review deployment settings first. The phone needs a connection to this server. There is no independent phone database or background sync.

## 5. Follow the Django MVT code

There is one Django app, `shops`, and one SQLite database.

```text
Shop (tenant) ─┬─< SizeChart
               └─< Branch ─┬──< User
                           └──< Customer ─┬──< Measurement
                                         └──< Order ──< OrderStatusChange
```

| File | What to look for |
| --- | --- |
| `shops/models.py` | Shop, Branch, User, Customer, Measurement, SizeChart and Order have UUID primary keys. A customer's branch determines access to measurements and orders. |
| `shops/admin.py` | Super Admin access, shop approval actions, and direct registration. |
| `shops/backends.py` | Shop status, subscription and license checks on login and session access. |
| `shops/recovery_views.py`, `shops/recovery.py`, `shops/delivery.py` | Profile verification, password reset, expiring codes, request limits and delivery. |
| `shops/limits.py` | Plan values and shared quota checks. |
| `shops/issuer.py`, `shops/licensing.py` | Private issuer, device ID and public verification. |
| `shops/activation.py` | Local installation and renewal. |
| `windows/`, `customer.py` | Customer build, program launcher and Windows setup. |
| `shops/urls.py` | Each URL points to a view. |
| `shops/views.py` | Views select the signed-in shop, check owner access, and pass data to templates. |
| `shops/finance.py` | Order values, deposits, final payments at pickup, delivered sales and outstanding balances in birr. |
| `shops/finance_assistant.py`, `shops/finance_llm.py`, `setup_finance_ai.py` | Local Qwen setup, question interpretation, owner-only calculations, customer balances and report links. |
| `shops/test_finance.py`, `shops/test_order_payments.py` | Deposits, status changes, exact totals, filters, permissions and license checks. |
| `shops/size_charts.py` | Owner-only size chart editor, list and deletion for the signed-in shop. |
| `shops/schedule.py` | Filter and paginate fittings and pickups within the user's branch permissions. |
| `shops/order_filters.py`, `shops/tracking_dashboard.py` | Order stages, assigned tailors, delivery alerts and workload totals based on the same filters. |
| `shops/ethiopian.py`, `shops/templatetags/ethiopian.py`, `static/shops/calendar.js` | Convert form input and display dates, and enhance the input with an offline calendar. |
| `shops/forms.py` | Forms validate input and restrict branch choices to the current shop. |
| `shops/templates/shops/` | HTML templates inherit from `base.html`. |
| `shops/locale/am/LC_MESSAGES/` | Amharic text in `django.po` and the compiled `django.mo` used by Django. |
| `static/shops/` | Offline styles, fonts, artwork, and password visibility controls. |
| `config/settings.py` | Database, login requirements, local hosts, session settings and recovery delivery from the private `.env` file. |
| `shops/tests.py`, `shops/test_admin.py`, `shops/test_approval.py`, `shops/test_language.py` | Shop isolation, Super Admin access, approval, and language tests. |
| `shops/test_customers.py`, `shops/test_measurements.py`, `shops/test_size_charts.py`, `shops/test_activation.py` | Customer access, search, measurements, size charts, archiving, device checks and license renewal. |
| `shops/test_orders.py` | Order prices, saved measurements, customer and branch permissions, search and archive actions. |
| `shops/test_order_progress.py`, `shops/test_order_filters.py`, `shops/test_tracking_dashboard.py` | Progress, history, assignment, transfers, filters, dashboard counts and access checks. |
| `shops/test_ethiopian.py`, `shops/test_schedule.py`, `shops/test_admin_dates.py` | Calendar boundaries, stored dates, order validation, schedule filters and Super Admin dates. |
| `config/test_delivery_settings.py`, `shops/test_password_reset.py`, `shops/test_recovery_contacts.py`, `shops/test_delivery.py` | Recovery flows, abuse limits, account access and simulated SMS and email delivery. |

To follow registration, start at `register/` in `shops/urls.py`, open `register()` in `views.py`, then read `RegistrationForm.register()` in `forms.py`. One transaction creates the shop, first branch, and owner.

To follow customer registration, start at `customers/add/` in `shops/urls.py`, then read `customer_form()` in `shops/views.py` and `CustomerForm` in `shops/forms.py`. For measurements, follow `measurement_form()` and `MeasurementForm`. First scope the customer with `customers_for(request.user)`, then look up each fitting through `customer.measurements`.

To follow an order, start at `order_form()`, then read `OrderForm` and `Order.save()`. Use `orders_for(request.user)` before looking up an order UUID. The `order_progress()` view locks the order and validates changes with `OrderProgressForm`. Use `Order.save()` to keep changes and their history in one transaction. Bulk updates skip history. The next feature is Notifications.

## 6. Development and recovery

After setup, activate the project virtual environment on Linux or macOS with `source .venv/bin/activate`. On Windows PowerShell use `.\.venv\Scripts\Activate.ps1`.

```bash
python manage.py check
python manage.py test
python manage.py runserver
```

Django debug pages are off by default. For local development only, use `DJANGO_DEBUG=1 python manage.py runserver` on Linux or macOS. Stop the launcher first if it is using the same port.

To edit Amharic wording, change the matching `msgstr` in `shops/locale/am/LC_MESSAGES/django.po`. Recompile with `python manage.py compilemessages -l am` if GNU gettext is installed, or `pybabel compile -d shops/locale -D django -l am` if Babel is installed. Restart the server and include both catalog files in any offline copy. These developer tools are optional for running the app.

To reset a forgotten owner or Super Admin password on the developer installation, activate the environment and run `python manage.py changepassword YOUR_USERNAME`. Replace `YOUR_USERNAME` with the actual username. This operates on the database of that installation only.

**Backup** — Stop the server and copy `db.sqlite3` to private storage. It contains every shop. Keep `.secret_key` and `.env` private too. Never distribute those files with a fresh installer. The developer ZIP contains source, migrations, assets and Python packages. It starts with an empty database and no issuer keys.
