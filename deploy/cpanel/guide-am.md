# Tailor Hub በcPanel እና MariaDB 10.11 ላይ

**የምትጭነው ፋይል** `dist/TailorHub-cPanel-MariaDB.zip` ነው። በcPanel ውስጥ **Setup Python App** እና **Terminal** ተጠቀም። በApplication Manager ደግመህ አትመዝግብ። አንድ ጭነትና አንድ ዳታቤዝ ለብዙ ሱቆች ይበቃሉ።

> **የዳታቤዝ መግቢያህን በደረጃ 1 ትፈጥራለህ።** phpMyAdmin ላይ የሚታየውን በ`cpses_` የሚጀምር ተጠቃሚ ወይም የcPanel ፓስወርድህን አትጠቀም። በደረጃ 6 ደግሞ የTailor Hub Super Admin መለያ ለብቻው ትፈጥራለህ።

MariaDB 10.11 ይሠራል። ይህ ጥቅል Python 3.11–3.14 በx86-64 Linux ላይ እና InnoDB ይጠቀማል። በሆስቱ ላይ `utf8mb3` ቢታይ የሰርቨሩን ቅንብር አትቀይር። ጥቅሉ ለአዲሱ ባዶ ዳታቤዝ ብቻ `utf8mb4` ይጠቀማል። ይህ የአዲስ ጭነት መመሪያ ነው። የቀድሞ SQLite መረጃ በራሱ አይዛወርም። [የDjango የMariaDB ድጋፍ](https://docs.djangoproject.com/en/5.2/ref/databases/#mariadb-notes) · [የMariaDB ፊደል ቅንብሮች](https://mariadb.com/docs/server/reference/data-types/string-data-types/character-sets/unicode)

## 1. ባዶ የMariaDB ዳታቤዝና ተጠቃሚ ፍጠር

1. በcPanel **Database Wizard** ብለህ ፈልግ። ምናሌው **MySQL Database Wizard** ቢባልም ለMariaDB ይሠራል። አስቀድመህ ለTailor Hub ባዶ ዳታቤዝና ተጠቃሚ ፈጥረህ ፈቃድ ከሰጠህ ወደ ደረጃ 2 ቀጥል።
2. **New Database** ላይ `tailorhub` ጻፍ። **Next Step** ተጫን።
3. **Username** ላይ `tailoruser` ጻፍ። **Password Generator** በመጠቀም ፓስወርድ ፍጠር። ለደረጃ 5 በግል የፓስወርድ ማስቀመጫህ ያዘው። **Create User** ተጫን።
4. ይህን ተጠቃሚ ከአዲሱ ዳታቤዝ ጋር ሲያገናኝ ለዚህ ዳታቤዝ ብቻ **ALL PRIVILEGES** ምረጥ። **Next Step** ተጫን።
5. በመጨረሻው ገጽ ወይም **Manage My Databases** ውስጥ የሚታዩትን **ሙሉ ስሞች** ቅዳ።

| ለምሳሌ cPanel የጨመረው ቅድመ ስም `abebe_` ከሆነ | በደረጃ 5 የምታስገባው |
|---|---|
| Database | `abebe_tailorhub` |
| Database username | `abebe_tailoruser` |

`abebe_` ምሳሌ ነው። የአንተ cPanel የሚያሳየውን ቅዳ። ቅድመ ስሙ ከታየ ሁለት ጊዜ አትጻፈው። ሰንጠረዦቹን በደረጃ 5 Tailor Hub ራሱ ይፈጥራል። SQL ፋይል ማስገባት አያስፈልግም። [የcPanel የDatabase Wizard መመሪያ](https://docs.cpanel.net/cpanel/databases/database-wizard/)

## 2. የTailor Hub አድራሻ አዘጋጅ

የተዘጋጀ ባዶ አድራሻና HTTPS ካለህ ወደ ደረጃ 3 ቀጥል።

1. **Domains → Create a New Domain** ተጫን። ለምሳሌ ዶሜይንህ `myshop.com` ከሆነ `app.myshop.com` መጠቀም ትችላለህ። በሁሉም ደረጃ የራስህን አድራሻ ተጠቀም።
2. **Share document root** ከታየ ምልክቱን አንሳ። የሕዝብ ፎልደሩን ለብቻው አስቀምጠህ **Submit** ተጫን። DNS በሌላ ቦታ ከሆነ በዚያ ላይ የ`app` አድራሻው ወደ ሆስቱ እንዲያመለክት አድርግ።
3. **SSL/TLS Status** ውስጥ ለዚህ አድራሻ ትክክለኛ ሰርተፊኬት መኖሩን አረጋግጥ።

[የcPanel ዶሜይን መመሪያ](https://docs.cpanel.net/cpanel/domains/domains/) · [SSL/TLS](https://docs.cpanel.net/cpanel/security/ssl-tls-status/)

## 3. Setup Python App ሙላ

**Software → Setup Python App → Create Application** ክፈት። በዚህ አድራሻ ላይ ባዶ Python App ካዘጋጀህ ያለውን **Edit** አድርግ። `tailorhubmysql` የፎልደር ስም ነው። MariaDB ላይም ይህንኑ ስም ተጠቀም።

| መስክ | የምታስገባው |
|---|---|
| Python version | `3.12` ካለ ምረጥ። ከ3.11 እስከ 3.14 ይቻላል። |
| Application root | `tailorhubmysql` |
| Application URL | የደረጃ 2 አድራሻ። ከጎኑ ያለውን የዱካ ሳጥን ባዶ ተወው። የግድ ከሆነ `/` አስገባ። |
| Application startup file | `passenger_wsgi.py` |
| Application Entry point | `application` |

**Create** ተጫን። በተፈጠረው Python App ላይ **Edit** ክፈት። ከላይ ያለውን **Enter to the virtual environment** ትዕዛዝ ሙሉውን ቅዳ። በአብዛኛው በ`source` ይጀምራል። ለደረጃ 5 ያስፈልግሃል። [Python App መፍጠር](https://support.cpanel.net/hc/en-us/articles/360057849753-How-to-register-an-application-with-Python-Selector) · [የትዕዛዙ መገኛ](https://cloudlinux.zendesk.com/hc/en-us/articles/4417170454418-How-to-enter-the-virtual-environment)

## 4. አዲሱን ZIP ጫን

1. በኮምፒውተርህ ከTailor Hub ፕሮጀክት `dist` ውስጥ **TailorHub-cPanel-MariaDB.zip** አግኝ።
2. በcPanel **File Manager → Home → tailorhubmysql** ክፈት። ይህ ፎልደር ከ`public_html` እና ከሌሎች ድረ ገጾች Document Root ውጭ መሆን አለበት።
3. cPanel በአዲሱ ፎልደር የሙከራ `passenger_wsgi.py` ከፈጠረ ወደ `passenger_wsgi.sample` ቀይረው። **Upload** ተጫን፣ ZIPውን ጫን፣ ወደ ፎልደሩ ተመልሰህ ZIPውን ምረጥ፣ **Extract** ተጫን።
4. በቀጥታ ከ`tailorhubmysql` ስር `manage.py`፣ `cpanel_setup.py` እና `passenger_wsgi.py` ማየት አለብህ።

[የFile Manager መመሪያ](https://docs.cpanel.net/cpanel/files/file-manager/)

## 5. የMariaDB መረጃውን አስገባ

በ**cPanel → Terminal** ውስጥ ከደረጃ 3 የቀዳኸውን ትዕዛዝ ለጥፈህ Enter በል። ከዚያ በዚያው Terminal ላይ እነዚህን ሁለት መስመሮች አስኪድ።

```bash
cd "$HOME/tailorhubmysql"
python cpanel_setup.py
```

**Tailor Hub | MariaDB / MySQL setup** ይላል። ጥያቄዎቹን አንድ በአንድ ሲያሳይህ እንዲህ መልስ። ከእያንዳንዱ መልስ በኋላ Enter ተጫን።

| በTerminal የምታየው | የምታስገባው |
|---|---|
| Website domain only | የደረጃ 2 አድራሻ፣ ለምሳሌ `app.myshop.com`። `https://` ወይም `/` አትጨምር። |
| Database name | ከደረጃ 1 የቀዳኸው ሙሉ የዳታቤዝ ስም፣ ለምሳሌ `abebe_tailorhub` |
| Database username | ከደረጃ 1 የቀዳኸው ሙሉ የተጠቃሚ ስም፣ ለምሳሌ `abebe_tailoruser` |
| Database host [localhost] | **Enter ብቻ ተጫን።** ይህ የሰርቨሩን የአካባቢ ግንኙነት ይመርጣል። |
| Database password (hidden) | በደረጃ 1 የፈጠርከውን **የMariaDB ተጠቃሚ ፓስወርድ** እዚህ ላይ ለጥፍ። ምንም ባይታይም Enter ተጫን። |

**MariaDB connected** ከዚያ **Setup complete** ከታየ ጭነቱ ተሳክቷል። ፓስወርዱ በግል ፎልደር በ`.cpanel-db.json` ውስጥ ይቀመጣል። ፋይሉ ፈቃድ `600` አለው። ይህን ፋይል አታጋራ። የMariaDB መረጃ በ`.env` መጻፍ ወይም `export` ማድረግ አያስፈልግም።

በphpMyAdmin ላይ **Localhost via UNIX socket** እና **SSL is not being used** የሚለው የዳታቤዙን ግንኙነት ይገልጻል። ደንበኞች ለሚከፍቱት ድረ ገጽ በደረጃ 2 ያዘጋጀኸው HTTPS እንደበራ ይቆይ።

## 6. Super Admin ፍጠር

በዚያው Terminal ውስጥ ይህን አስኪድ።

```bash
python manage.py createsuperuser
```

የTailor Hub አስተዳዳሪ ስም፣ ሙሉ ስምና አዲስ ፓስወርድ አስገባ። ፓስወርዱን ለማረጋገጥ ደግመህ ጻፍ።

## 7. Restart አድርግና ግባ

1. **Setup Python App → የፈጠርከው መተግበሪያ → Restart** ተጫን። `python3 start.py` አያስፈልግም።
2. የራስህን አድራሻ ተጠቅመህ `https://app.myshop.com/admin/` ክፈት። የSSL ስህተት ከሌለ በደረጃ 6 በፈጠርከው መለያ ግባ።
3. **Register shop with owner** ተጫን። የሙከራ ሱቅ፣ ቅርንጫፍና ባለቤት ፍጠር። በሌላ የአሳሽ መስኮት `https://app.myshop.com/login/` ከፍተህ በባለቤቱ መለያ ግባ። የሙከራ ትዕዛዝ መዝግብ።

## 8. ለደንበኞች ከመክፈትህ በፊት

- በphpMyAdmin ውስጥ የደረጃ 1 ዳታቤዝ ላይ `shops_shop`፣ `shops_user` እና `shops_order` እንዳሉ አረጋግጥ። በሆስቱ የMariaDB ምትኬ አዘጋጅና እንደሚመለስ ፈትሽ።
- በአሳሽ ውስጥ `/.cpanel-db.json` እና `/.secret_key` ወደ አድራሻህ ስትጨምር 403 ወይም 404 መታየት አለበት። ፋይል ከወረደ መተግበሪያውን አቁም፣ ፎልደሩን አስተካክልና የተጋለጠውን ፓስወርድና ቁልፍ ቀይር።
- `security.W004` ቢታይ HSTS ገና እንዳልበራ ያሳያል። ጥቅሉ HTTPS ያስገድዳል። ከሆስቱ ጋር የSSL ዕድሳትን፣ HSTSንና የመግቢያ ሙከራ ገደብን አረጋግጥ። [የDjango መመሪያ](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)

## 9. ኢሜይልና SMS ካስፈለጉህ

ለይለፍ ቃል መልሶ ማግኛ ከ`manage.py` ጎን በሆስቱ የግል ፎልደር ላይ የተለየ `.env` ፍጠር። ፈቃዱን `600` አድርግ። የGmail ወይም SMS ቅንብርህን አስገብተህ Python App ላይ **Restart** ተጫን። ከዚያ የባለቤቱን አድራሻ **My profile → Password recovery** ውስጥ አረጋግጥ።

## ስህተት ካጋጠመህ

| የሚታየው | መፍትሔ |
|---|---|
| Database error 1045 | ሙሉ የMariaDB ተጠቃሚ ስምና ፓስወርድ አረጋግጥ። በደረጃ 5 እንደገና ሞክር። |
| Database error 1044 | **Manage My Databases → Add User To Database** ውስጥ የፈጠርከውን user ከአዲሱ ዳታቤዝ ጋር አገናኝ። ፈቃዶቹን አረጋግጥ። |
| Database error 1049 | የዳታቤዙን ሙሉ ስም ቅዳ። የcPanel ቅድመ ስሙን እንዳልረሳኸው አረጋግጥ። |
| Database error 2003 | በTerminal ውስጥ `python cpanel_setup.py` ድገም። ሆስቱን የMariaDB UNIX socket ሙሉ ዱካ ጠይቀህ በDatabase host ላይ አስገባ። |
| models.W044 | የDjango መደበኛ የቅርንጫፍ ስም ማጣሪያ በMariaDB አይደገፍም። ይህ ጥቅል በ`0014_mariadb_branch_names` ተመሳሳይ ስም በአንድ ሱቅ ሁለት ጊዜ እንዳይገባ ይከላከላል። `Setup complete` መታየቱን አረጋግጥ። |
| Database is not empty | ያለውን መረጃ ጠብቅ። በደረጃ 1 አዲስ ባዶ ዳታቤዝ ፍጠር። |
| 500 ወይም 503 | የPassenger መዝገብና የደረጃ 3 ፋይል ስም አረጋግጥ። ፓስወርድ ወይም ቁልፍ አታጋራ። |

ጥቅሉ በተለየ MariaDB 10.11.14 የሙከራ አካባቢ ተፈትሿል። በራስህ ሆስት ላይ DNS፣ HTTPS፣ Passenger እና የMariaDB ግንኙነት መፈተሽ ይቀራል።
