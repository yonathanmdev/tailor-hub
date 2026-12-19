# Tailor Hub በcPanel ላይ የመጫኛ መመሪያ

በአንድ cPanel መለያ እና በአንድ ድረ ገጽ ብዙ ሱቆችን ማስተዳደር ትችላለህ። ለእያንዳንዱ ሱቅ በSuper Admin ውስጥ አዲስ ሱቅና ባለቤት ትመዘግባለህ። ለእያንዳንዱ ሱቅ ድጋሚ መጫን አያስፈልግም።

> **ይህ የአዲስ ጭነት መመሪያ ነው።** የምትጭነው ፋይል `dist/TailorHub-cPanel.zip` ነው። አዲስ ዳታቤዝ ይፈጠራል። በኮምፒውተርህ ላይ ያሉ ትዕዛዞች፣ መለያዎችና የይለፍ ቃሎች በራሳቸው አይዛወሩም።

## 1. የሆስቲንግ ፕላንህን አረጋግጥ

በcPanel ፍለጋ ላይ **Setup Python App** ወይም **Application Manager** ብለህ ፈልግ። ለዚህ መመሪያ **Terminal** ወይም SSH መጠቀም ያስፈልጋል። ምናሌው ከጠፋ ወይም ፕላኑን ገና ካልገዛህ ይህን ጽሑፍ ለሆስቲንግ ኩባንያው መላክ ትችላለህ።

> Does my cPanel plan support a Django 5.2 app at the root of a subdomain using Python 3.11–3.14, Passenger WSGI, pip, a virtual environment and Terminal or SSH? I need x86-64 Linux with glibc, SQLite 3.31+ with JSON1 on persistent local disk, HTTPS, and a private app folder outside all web document roots. Does Passenger pass HTTPS and the real client IP to Django? Are outbound SMTP (465 or 587) and HTTPS (443) allowed for password recovery?

ጥቅሉ SQLite ይጠቀማል። ይህ በአንድ ጊዜ ጥቂት ሰዎች መረጃ ለሚያስገቡበት ሥራ ተስማሚ ነው። ብዙ ሱቆች በአንድ ጊዜ ትዕዛዞችን ሲመዘግቡ ወይም ሆስቱ ዳታቤዙን በኔትወርክ ዲስክ ላይ ካስቀመጠ ችግር ሊፈጠር ይችላል። ለከፍተኛ አጠቃቀም ወደ PostgreSQL ማዛወር አንዱ አማራጭ ነው። ይህ ለውጥ ተጨማሪ የኮድ ማስተካከያና ሙከራ ይፈልጋል። [Django እና SQLite](https://docs.djangoproject.com/en/5.2/ref/databases/#sqlite-notes) · [የSQLite የኔትወርክ ገደቦች](https://sqlite.org/useovernet.html)

## 2. የድረ ገጹን አድራሻና HTTPS አዘጋጅ

1. **cPanel → Domains → Create a New Domain** ክፈት። ለምሳሌ የምንጠቀመው `app.example.com` ነው። በሁሉም ደረጃ በራስህ አድራሻ ተካው። ለዚህ ጭነት እንደ `example.com/tailorhub/` ያለ ንዑስ ዱካ አትጠቀም።
2. ዋናው ድረ ገጽህ እንዳይነካ **Share document root** ከታየ ምልክቱን አንሳ። ለአዲሱ አድራሻ የራሱን የሕዝብ ፎልደር አስቀምጥ። ለምሳሌ `public_html/app`። **Submit** ተጫን።
3. DNS የሚተዳደረው በሌላ ኩባንያ ከሆነ በዚያ ላይ የ`app` **A record** ወደ ሆስቱ የሰጠህ IPv4 እንዲያመለክት አድርግ። በcPanel ከሆነ **Zone Editor** ውስጥ ያለውን አረጋግጥ። ዋናውን ዶሜይንና የኢሜይል መዝገቦች አትቀይር።
4. **Security → SSL/TLS Status** ውስጥ አዲሱ አድራሻ ትክክለኛ ሰርተፊኬት እንዳለው አረጋግጥ። ካስፈለገና አማራጩ ካለ **Run AutoSSL** ተጫን። ከዚያ **Domains → Force HTTPS Redirect** ካለ ለዚህ አድራሻ አብራ።

[የcPanel ዶሜይን መመሪያ](https://docs.cpanel.net/cpanel/domains/domains/) · [DNS](https://docs.cpanel.net/cpanel/domains/zone-editor/) · [SSL/TLS](https://docs.cpanel.net/cpanel/security/ssl-tls-status/)

## 3. ከሁለቱ መንገዶች አንዱን ምረጥ

### A · Setup Python App ካለ

**Software → Setup Python App → Create Application** ክፈት። ሁለቱም ምናሌዎች ካሉ ይህን መንገድ ተጠቀም።

| የcPanel መስክ | የምታስገባው |
|---|---|
| Python version | `3.12` ወይም ከ3.11 እስከ 3.14 ያለ ስሪት |
| Application root | `tailorhub` |
| Application URL | የራስህን አድራሻ ምረጥ። የURI ሳጥኑን ባዶ ተወው። የግድ ከሆነ `/` ጻፍ። |
| Application startup file | `passenger_wsgi.py` |
| Application Entry point | `application` |
| Passenger log file | ካስፈለገ `/home/USERNAME/tailorhub-passenger.log` ላይ የራስህን የHome ዱካ ተጠቀም። |

**Create** ተጫን። የተፈጠረውን መተግበሪያ **Edit** ስትከፍት የሚታየውን **Enter to the virtual environment** ትዕዛዝ ሙሉውን ቅዳ። ለደረጃ 5 ያስፈልግሃል። [የcPanel የPython Selector መመሪያ](https://support.cpanel.net/hc/en-us/articles/360057849753-How-to-register-an-application-with-Python-Selector) · [የCloudLinux ማብራሪያ](https://cloudlinux.zendesk.com/hc/en-us/articles/4417170454418-How-to-enter-the-virtual-environment)

### B · Application Manager ብቻ ካለ

በ**File Manager → Home** ውስጥ `tailorhub` የሚባል አዲስ ፎልደር ፍጠር። በደረጃ 6 ላይ መተግበሪያውን ትመዘግባለህ። [የcPanel የWSGI መመሪያ](https://docs.cpanel.net/knowledge-base/web-services/how-to-install-a-python-wsgi-application/)

## 4. ZIPውን ጫን

1. **File Manager → Home → tailorhub** ክፈት። የዚህ ፎልደር የTerminal ዱካ `$HOME/tailorhub` ነው። ከማንኛውም ድረ ገጽ **Document Root** ውጭ መሆኑን አረጋግጥ።
2. አዲሱ Python App የሙከራ `passenger_wsgi.py` ከፈጠረ ስሙን ወደ `passenger_wsgi.sample` ቀይር። በዚህ ፎልደር የሌላ መተግበሪያ ፋይሎች ካሉ አትደራርብባቸው።
3. **Upload** ተጫን። ከኮምፒውተርህ `dist/TailorHub-cPanel.zip` ምረጥ። ሲጨርስ ወደ ፎልደሩ ተመልሰህ ZIPውን ምረጥ። **Extract** ተጫን።
4. `manage.py`፣ `passenger_wsgi.py`፣ `cpanel_setup.py`፣ `config`፣ `shops`፣ `static` እና `wheels` በቀጥታ በ`tailorhub` ውስጥ መኖራቸውን አረጋግጥ። [የFile Manager መመሪያ](https://docs.cpanel.net/cpanel/files/file-manager/)

> **የግል ፋይሎችን ጠብቅ።** ሙሉ ፕሮጀክትህን፣ `.env`፣ `.secret_key`፣ `.licenses` ወይም የቆየውን `db.sqlite3` አትጫን። የWindows ፈቃድ ማውጫ ቁልፍ በኮምፒውተርህ ላይ ይቆይ። የኦንላይን ሱቆችን በዚህ ድረ ገጽ ማስተዳደር ትችላለህ።

## 5. በcPanel Terminal ውስጥ ጭነቱን አጠናቅቅ

[Advanced → Terminal](https://docs.cpanel.net/cpanel/advanced/terminal/) ክፈት ወይም በSSH ወደ ሆስቱ ግባ። ትዕዛዞቹን በሆስቱ ላይ አስኪድ።

**A ከመረጥክ** በደረጃ 3 ከPython App የቀዳኸውን ትዕዛዝ ለጥፈህ Enter በል። ከዚያ ይህን አስኪድ።

```bash
cd "$HOME/tailorhub"
python --version
```

**B ከመረጥክ** የሚከተሉትን አስኪድ። `python3` ከ3.11 እስከ 3.14 መሆኑን መጀመሪያ አረጋግጥ። ሆስቱ `python3.12` የሚል ትዕዛዝ ከሰጠህ በ`python3` ምትክ ተጠቀም።

```bash
cd "$HOME/tailorhub"
python3 --version
python3 -m venv .venv
source .venv/bin/activate
```

**ለሁለቱም መንገዶች** በዚያው Terminal ውስጥ ይህን አስኪድ።

```bash
python cpanel_setup.py
```

**Website domain only** ሲል የራስህን አድራሻ ብቻ ጻፍ። `https://`፣ የፖርት ቁጥርና `/` አትጨምር። `app.example.com` ለማሳያ ስለሆነ ፕሮግራሙ አይቀበለውም።

ይህ ትዕዛዝ ከZIPው ውስጥ የPython ፓኬጆችን ይጭናል፣ SQLiteን ይፈትሻል፣ ዳታቤዙንና የግል ቁልፉን ይፈጥራል፣ የDjango ማረጋገጫዎችን ያስኬዳል። አድራሻውን በ`.cpanel-host` ያስቀምጣል። Passenger ያንን ፋይል አንብቦ HTTPS ያበራል፣ Debug ያጠፋል። `export`፣ `python3 start.py` ወይም `runserver` አያስፈልግም። WhiteNoise የድረ ገጹን ፋይሎች ያቀርባል።

**Setup complete** ሲል የSuper Admin መለያ ፍጠር።

```bash
python manage.py createsuperuser
```

የተጠቃሚ ስም፣ ሙሉ ስምና ለዚህ መለያ ብቻ የምትጠቀምበትን ጠንካራ ፓስወርድ አስገባ። ፓስወርዱ ስትጽፍ በስክሪኑ ላይ አይታይም።

## 6. ድረ ገጹን አስነሳ

**A ከመረጥክ** ወደ **Setup Python App → Edit** ተመልሰህ **Restart** ተጫን።

**B ከመረጥክ** ወደ **Software → Application Manager → Register Application** ግባ። የሚከተሉትን ሞልተህ **Deploy** ተጫን። [የApplication Manager መመሪያ](https://docs.cpanel.net/cpanel/software/application-manager/)

| መስክ | ዋጋ |
|---|---|
| Application Name | `TailorHub` |
| Deployment Domain | የራስህ አድራሻ |
| Base Application URL | `/` |
| Application Path | `tailorhub` |
| Deployment Environment | `Production` |

በኋላ የፋይል ለውጥ ስታደርግ ለመንገድ B ይህን ትዕዛዝ ተጠቀም። በቀጣዩ ጥያቄ Passenger ለውጡን ያነባል።

```bash
cd "$HOME/tailorhub"
mkdir -p tmp
touch tmp/restart.txt
```

## 7. መጀመሪያ በሙከራ ሱቅ ፈትሽ

1. በራስህ አድራሻ `https://app.example.com/admin/` ክፈት። የሰርተፊኬት ስህተት ከታየ እስኪስተካከል መግቢያ መረጃ አታስገባ። የፈጠርከውን Super Admin ተጠቅመህ ግባ።
2. **Register shop with owner** ተጫን። በሙከራ ስሞች ሱቅ፣ ቅርንጫፍና ባለቤት ፍጠር። የተጠቃሚ ስሞች በሁሉም ሱቆች የተለያዩ መሆን አለባቸው።
3. በሌላ የግል የአሳሽ መስኮት `https://app.example.com/login/` ክፈት። በሱቅ ባለቤቱ መለያ ግባ። አማርኛ ምረጥ፣ የሙከራ ደንበኛና ትዕዛዝ መዝግብ። ከስልክህም ተመሳሳይ አድራሻ ክፈት።
4. ሱቆች ራሳቸውን በ`/register/` መመዝገብ ይችላሉ። በSuper Admin ላይ **Shops → Approve pending shops → Go** እስክትል ድረስ ይጠብቃሉ።
5. የ`http://` አድራሻ ወደ `https://` እንደሚቀየር አረጋግጥ። አዲስ መስኮት ከፍተህ በአድራሻህ መጨረሻ `/db.sqlite3` እና `/.secret_key` ስትጨምር 403 ወይም 404 መታየት አለበት። ፋይል ከወረደ ድረ ገጹን አቁም፣ የሕዝብ ፎልደሩን አስተካክልና የተጋለጡ ቁልፎችን ቀይር።

## 8. የኢሜይልና SMS መልሶ ማግኛ ካስፈለገህ

በ**File Manager → Settings → Show Hidden Files** የተደበቁ ፋይሎችን አሳይ። ከ`manage.py` ጎን `.env` ፍጠር። **Permissions** ወደ `600` ቀይር። ለምትጠቀመው አገልግሎት ብቻ ዋጋ ሙላ። የሆስቱን የወጪ ግንኙነት ፈቃድ ቀድመህ አረጋግጥ።

```ini
TAILOR_EMAIL_HOST=smtp.gmail.com
TAILOR_EMAIL_PORT=587
TAILOR_EMAIL_SSL=0
TAILOR_EMAIL_FROM=
TAILOR_EMAIL_USER=
TAILOR_EMAIL_PASSWORD=
SMS_API_URL=https://smsethiopia.et/api/sms/send
SMS_API_KEY=
```

በ`FROM` እና `USER` ሁለቱም ላይ የላኪውን Gmail አድራሻ ከ`=` በኋላ ጻፍ። በ`TAILOR_EMAIL_PASSWORD` ላይ ለዚህ ሰርቨር የተፈጠረ [Gmail App Password](https://support.google.com/accounts/answer/185833?hl=en) አስገባ። ለዚህ የGoogle መለያህ ላይ 2-Step Verification ያስፈልጋል። ፖርት `587` በTailor Hub ውስጥ ከ`SSL=0` ጋር STARTTLS ይጠቀማል። ፖርት `465` ከመረጥክ `TAILOR_EMAIL_SSL=1` አድርግ። ለSMS ቁልፉን ከ`SMS_API_KEY=` ቀጥሎ ጻፍ። ቁልፎችን በቻት አታጋራ።

ፋይሉን አስቀምጥ፣ ደረጃ 6 ላይ ባለው መንገድ አስነሳ። በሱቅ ባለቤት ወይም በሠራተኛ መለያ **My profile → Password recovery** ውስጥ የተጠቃሚውን ኢሜይል ወይም ስልክ አረጋግጥ። ለSuper Admin የይለፍ ቃል ለመቀየር በደረጃ 5 የPython አካባቢ ውስጥ `python manage.py changepassword USERNAME` ተጠቀም።

## 9. ለደንበኞች ከመክፈትህ በፊት

- ለዳታቤዙ መደበኛ ምትኬ አዘጋጅ። ከታች ያለውን ትዕዛዝ በደረጃ 5 የPython አካባቢ ውስጥ ስታስኬድ የአሁኑን ዳታቤዝ በተለየ ፋይል ያስቀምጣል። ይህ የአንድ ጊዜ ምትኬ ነው።

```bash
cd "$HOME/tailorhub" &&
umask 077 &&
mkdir -p "$HOME/tailor-backups" &&
python - <<'PY'
from datetime import datetime
from pathlib import Path
import sqlite3

target = Path.home() / "tailor-backups" / datetime.now().strftime("hub-%Y%m%d-%H%M%S.sqlite3")
with sqlite3.connect("file:db.sqlite3?mode=ro", uri=True) as source:
    with sqlite3.connect(target) as backup:
        source.backup(backup)
        print(target, backup.execute("PRAGMA integrity_check").fetchone()[0])
PY
```

- `ok` እንደታየ አረጋግጥ። ምትኬውን፣ `.secret_key` እና ካለ `.env` ወደ ሌላ የተጠበቀ ቦታ በምስጠራ አስቀምጥ። በተለየ የሙከራ አካባቢ መልሰህ መክፈት እንደምትችል አረጋግጥ።
- ብዙ Passenger ሂደቶች ሲኖሩ የመግቢያ ሙከራ ቆጠራ በየሂደቱ ይለያያል። ከሆስቱ ጋር የጋራ የጥያቄ ገደብ፣ የ`REMOTE_ADDR` ትክክለኛነትና የሰርቨር ዝማኔዎችን አረጋግጥ። [የDjango ካሽ መመሪያ](https://docs.djangoproject.com/en/5.2/topics/cache/#local-memory-caching) · [የማሰማሪያ ማረጋገጫዎች](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
- `security.W004` በሙከራ ጭነት ላይ ታይቷል። የHTTPS ማስተላለፊያ በርቷል። HSTS ግን በጥቅሉ ውስጥ አልበራም። HTTPS እና የሰርተፊኬት ዕድሳት ከተረጋገጡ በኋላ ከሆስቱ ጋር HSTS በአጭር ጊዜ ገደብ ጀምረህ ፈትሽ። [የDjango የHSTS መመሪያ](https://docs.djangoproject.com/en/5.2/ref/middleware/#http-strict-transport-security)

## ችግር ካጋጠመህ

| የሚታየው | መጀመሪያ የምታረጋግጠው |
|---|---|
| Python App የለም | ሆስቱ Python WSGIና Passenger ይደግፍ እንደሆነ ጠይቅ። የPHP አገልግሎት ብቻ ካለ ይህ ጭነት አይሠራም። |
| የሙከራ ገጽ ብቻ ይታያል | በ`tailorhub` ውስጥ ያለው `passenger_wsgi.py` ከZIPው መምጣቱንና የዶሜይኑ URL በ`/` ላይ መመዝገቡን አረጋግጥ። Restart አድርግ። |
| 400 Bad Request | በ`.cpanel-host` ውስጥ ያለው ስም በአሳሹ ላይ ከምትጠቀመው አድራሻ ጋር ይመሳሰል። የተሳሳተ ከሆነ በFile Manager አርመህ Restart አድርግ። `*` አትጠቀም። |
| 403 CSRF ወይም Too many redirects | ሆስቱ HTTPSን ለPassenger እንደሚያሳውቅ አረጋግጥ። ማንኛውንም በደንበኛ የተላከ የፕሮክሲ ራስጌ በቀጥታ አትመን። [የDjango የፕሮክሲ መመሪያ](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header) |
| 500 ወይም 503 | የPassenger መዝገብ ወይም **Metrics → Errors** ክፈት። የPython ስሪት፣ የመተግበሪያው ዱካና `Setup complete` መታየቱን አረጋግጥ። |
| No matching distribution | ሆስቱ የሚጠቀመውን Pythonና የLinux ዓይነት አረጋግጥ። ጥቅሉ ለx86-64 Linux ከglibc ጋር ተዘጋጅቷል። |
| database is locked | ስንት ሰዎች በአንድ ጊዜ እየመዘገቡ እንደሆነ አረጋግጥ። ከተደጋገመ የዳታቤዝ ማዛወሪያ አቅድ። |

በተለየ የLinux ሙከራ አካባቢ ጭነቱና የDjango መግቢያ ተፈትሸዋል። በአቅራቢህ ላይ የDNS፣ SSL፣ Passenger፣ የኢሜይልና የSMS ግንኙነት መፈተሽ ይቀራል።
