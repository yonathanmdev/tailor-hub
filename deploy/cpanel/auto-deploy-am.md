# ከGitHub ወደ Tailor Hub በራሱ እንዲዘምን

በኮምፒውተርህ ያሉትን ሁለት branch ወደ GitHub ትጭናለህ። የመጀመሪያውን Pull Request ካዋሃድክ በኋላ cPanelን አንድ ጊዜ ታገናኛለህ። ከዚያ በኋላ ወደ `main` የተዋሃደ ለውጥ ፈተናውን ሲያልፍ cPanel በየ5 ደቂቃው ፈትሾ ይጭነዋል።

> **አሁን የሚሠራውን ድረ ገጽ እንጠቀማለን።** አዲስ Python App፣ ዳታቤዝ ወይም ከውጭ SSH መግቢያ አያስፈልግም። ሥራውን ከመጀመርህ በፊት የMariaDB ዳታቤዝህንና የ`tailorhubmysql` ፎልደርህን ምትኬ ያዝ።

## 1. በኮምፒውተርህ ያሉትን ሁለት branch ጫን

በፕሮጀክቱ **VS Code Terminal** ውስጥ ትዕዛዞቹን በቅደም ተከተል አስኪድ። የመጀመሪያው push ከተሳካ በኋላ ሁለተኛውን አስኪድ።

```bash
cd ~/projects/tailor-hub
git push -u origin main
git push -u origin cpanel-auto-deploy
```

`main` ላይ አሁን ያለው ኮድ፣ `cpanel-auto-deploy` ላይ ደግሞ የዝማኔ ለውጡ አለ። ሁለቱም commit ተደርገዋል። `git init`፣ `git add .` ወይም ተጨማሪ commit አያስፈልግም።

[የGitHub ማከማቻህ](https://github.com/yonathanmdev/tailor-hub) Public ነው። ከpush በኋላ ኮዱን ሁሉም ማንበብ ይችላል። `.env`፣ `.secret_key`፣ `.cpanel-db.json`፣ የፈቃድ ቁልፎችና የሱቅ ዳታቤዝ ከGit ውጭ ናቸው። የGitHub መግቢያ ከጠየቀ በራስህ መለያ ግባ። ከደረጃ 3 የምትፈጥረው token ለcPanel ንባብ ብቻ ነው።

## 2. የመጀመሪያውን Pull Request አዋህድ

1. [ሁለቱን branch አወዳድር](https://github.com/yonathanmdev/tailor-hub/compare/main...cpanel-auto-deploy?expand=1)። **base** ላይ `main`፣ **compare** ላይ `cpanel-auto-deploy` መሆኑን አረጋግጥ።
2. **Create pull request** ተጫን። የተለወጡትን አራት ፋይሎች በ**Files changed** እይ። ፈተና ከጀመረ እስኪያልፍ ጠብቅ። **Merge pull request → Confirm merge** ተጫን።
3. [Actions → Tailor Hub cPanel](https://github.com/yonathanmdev/tailor-hub/actions/workflows/cpanel.yml) ላይ የ`main` **push** ፈተናው አረንጓዴ እስኪሆን ጠብቅ። ውጤቱን ከፍተህ ከታች **Artifacts** ላይ በ`tailorhub-` የሚጀምር ጥቅል መኖሩን አረጋግጥ። ጥቅሉን ራስህ ማውረድ አያስፈልግም።

GitHub Actions የDjango ፈተናዎችን ያስኬዳል፣ የMariaDB ጥቅል ይሠራል፣ ከዚያም [የተዋሃደውን PR](https://docs.github.com/en/rest/commits/commits#list-pull-requests-associated-with-a-commit) ያረጋግጣል። የተከፈተ PR ብቻ፣ የወደቀ ፈተና ወይም በቀጥታ `main` ላይ የተደረገ push ለcPanel ጥቅል አያዘጋጅም።

## 3. ለcPanel የንባብ ፈቃድ ፍጠር

[Fine-grained token መፍጠሪያውን ክፈት](https://github.com/settings/personal-access-tokens/new)። ኮዱ Public ቢሆንም GitHub የተፈተነውን [የActions ጥቅል ለማውረድ](https://docs.github.com/en/rest/actions/artifacts#download-an-artifact) የንባብ ፈቃድ ይፈልጋል።

| የGitHub መስክ | የምትመርጠው |
|---|---|
| Token name | `Tailor Hub cPanel` |
| Resource owner | `yonathanmdev` |
| Expiration | የምታስታውሰው የማብቂያ ቀን ምረጥ |
| Repository access | **Only select repositories** → `yonathanmdev/tailor-hub` |
| Permissions → Add permissions | **Actions → Read-only**። በራሱ የሚጨመረው Metadata ይቆይ። |

**Generate token** ተጫን። ቁልፉን ቅዳና ለደረጃ 5 በግል አስቀምጠው። [የGitHub የtoken መመሪያ](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)

> ቁልፉን በchat፣ በGit፣ በCron command ወይም በፎቶ አታጋራ። የcPanelና የMariaDB ፓስወርድህን በGitHub ማስገባት አያስፈልግም።

## 4. አንድ ፋይል ወደ cPanel ጫን

1. በኮምፒውተርህ ከዚህ መመሪያ ጎን ያለውን `dist/auto_deploy.py` አግኝ። ዋናው ቅጂ `deploy/cpanel/auto_deploy.py` ውስጥ ነው።
2. በ**cPanel → File Manager → Home → tailorhubmysql** ግባ። `manage.py` እና `passenger_wsgi.py` እንዳሉ አረጋግጥ። **Upload** ተጭነህ `auto_deploy.py` ብቻ ጫን።
3. `tailorhub.ltbdev.com` የዶሜይኑ ፎልደር ነው። በዚያ ወይም በ`public_html` ውስጥ የዝማኔ ፋይሉን አታስቀምጥ። የቆየውን ZIP እንደገና አትጫን።

## 5. በcPanel Terminal አንድ ጊዜ አገናኝ

**Setup Python App → tailorhubmysql → Edit** ውስጥ የሚታየውን **Enter to the virtual environment** ትዕዛዝ ሙሉውን ቅዳ። በ**cPanel → Terminal** ውስጥ ለጥፈህ Enter በል። ከመስመሩ መጀመሪያ `((tailorhubmysql:3.11))` ካየህ ዝግጁ ነህ።

```bash
cd "$HOME/tailorhubmysql"
python auto_deploy.py setup
```

**GitHub token with Actions read access (hidden)** ሲል የደረጃ 3 ቁልፍህን እዚያው ለጥፈህ Enter በል። ስትለጥፍ ምንም ፊደል አይታይም። ቁልፉ በሰርቨሩ የግል ፎልደር `.tailor-deploy/access.json` ውስጥ በ`600` ፈቃድ ይቀመጣል።

**Workflow found** ከሚለው ቀጥሎ የሚታየውን ረጅም ትዕዛዝ በሙሉ ቅዳ። በሰርቨርህ Python ዱካ ይጀምራል፣ በ`2>&1` ያልቃል። ለደረጃ 6 ያስፈልግሃል።

## 6. በየ5 ደቂቃው እንዲፈትሽ አድርግ

1. **cPanel → Advanced → Cron Jobs → Add New Cron Job** ክፈት።
2. **Common Settings** ላይ **Once Per Five Minutes** ምረጥ። በእጅ የምትሞላ ከሆነ የታችኛውን ሰንጠረዥ ተጠቀም።
3. **Command** ላይ ከደረጃ 5 የቀዳኸውን ትዕዛዝ ብቻ ለጥፍ። **Add New Cron Job** ተጫን። በ**Current Cron Jobs** ውስጥ አንድ ጊዜ ብቻ ይታይ።

| Minute | Hour | Day | Month | Weekday |
|---|---|---|---|---|
| `*/5` | `*` | `*` | `*` | `*` |

በCommand ውስጥ የጊዜ ሰሌዳውን አትድገም። ሆስቱ ረዘም ያለ ጊዜ የሚፈቅድ ከሆነ ያንን ምረጥ። [የcPanel Cron Jobs መመሪያ](https://docs.cpanel.net/cpanel/advanced/cron-jobs/)

## 7. የመጀመሪያውን ዝማኔ አረጋግጥ

ከደረጃ 5 በከፈትከው cPanel Terminal ውስጥ የመጀመሪያውን ዝማኔ ወዲያውኑ ለመጫን እነዚህን አስኪድ። `deploy` በእውነት ድረ ገጹን ያዘምናል።

```bash
python auto_deploy.py deploy
python auto_deploy.py status
```

`deployed` ብሎ የcommit ቁጥር ያሳያል። Cron ቀድሞ ከጫነው `already current` ይላል። በ`status` የሚታየውን ቁጥር ከGitHub Actions የ`main` commit ጋር አነጻጽር። [የTailor Hub መግቢያ ገጽህን](https://tailorhub.ltbdev.com/login/) ከፍተህ መግባት እንደምትችልና የሱቅ መረጃህን አረጋግጥ።

ከ5 ደቂቃ በኋላ `python auto_deploy.py status` ደግመህ አስኪድ። **Last cron check** ላይ የመጨረሻ ምርመራውን ሰዓት በUTC ታያለህ። **configured** ብቻውን መታየቱ Cron መሥራቱን አያረጋግጥም።

## 8. ለቀጣይ ለውጦች ይህን ተከተል

በኮምፒውተርህ ላይ ከPR merge በኋላ `main` አዘምን። አዲስ ለውጥ ስትጀምር የሚገልጸውን የbranch ስም ምረጥ። ለምሳሌ የትዕዛዝ ገጹን ለማሻሻል እንዲህ ትጀምራለህ።

```bash
git switch main
git pull --ff-only origin main
git switch -c improve-orders
```

ከለወጥክ በኋላ `git status` እይ። ከታች ያለውን የምሳሌ ፋይል በቀየርከው ፋይል ስም ተካ። የግል መረጃ እንዳልገባ በ`git diff --cached` ፈትሽ።

```bash
git status
git add -- shops/templates/shops/orders.html
git diff --cached
git commit -m "Improve the orders page"
git push -u origin improve-orders
```

በGitHub አዲስ PR ወደ `main` ክፈት። ለውጡንና ፈተናዎቹን አረጋግጠህ አዋህድ። በሌላ ሰው የቀረበ PR ከሆነ በተለይ የworkflow፣ የbuild እና የዳታቤዝ migration ለውጦችን ተመልከት። የምታዋህደው ኮድ በሰርቨርህ ላይ ይሠራል።

በcPanel ላይ በእጅ `git pull` አታድርግ። ለሰርቨሩ የተዘጋጀው ጥቅል የMariaDB ቅንብር ይዟል። አዲስ Python ፋይል በፕሮጀክቱ ላይ ስትጨምር `deploy/cpanel/build.py` ላይ በጥቅሉ ውስጥ መግባቱን ፈትሽ። የዝማኔ ፕሮግራሙ `auto_deploy.py` ራሱ ሲለወጥ ብቻ ደረጃ 4 ላይ ያለውን ፋይል ከአዲሱ `deploy/cpanel/` ቅጂ እንደገና ጫን።

## 9. ዝማኔ ማቆምና ወደ ቀድሞው ኮድ መመለስ

ከደረጃ 5 የPython አካባቢ ውስጥ **ለምትፈልገው ሥራ አንዱን ትዕዛዝ ብቻ** ምረጥ።

| ሥራ | በcPanel Terminal የምታስኬደው |
|---|---|
| ያለውን ሁኔታ ማየት | `python auto_deploy.py status` |
| አዲስ ዝማኔ ማቆም | `python auto_deploy.py pause` |
| ወደ ቀድሞው ኮድ መመለስና ዝማኔውን ማቆም | `python auto_deploy.py rollback` |
| ችግሩ ከተፈታ በኋላ ዝማኔን መፍቀድ | `python auto_deploy.py resume` |

> **Rollback የሚመልሰው ኮዱን ብቻ ነው።** የMariaDB ለውጥ በራሱ አይመለስም። የቀድሞው ኮድ ከአዲሱ የሰንጠረዥ ቅርጽ ጋር መሥራቱን አረጋግጥ። መረጃን የሚያስወግድ migration ከማዋሃድህ በፊት ዝማኔውን አቁምና የተሟላ የዳታቤዝ ምትኬ ያዝ።

ስርዓቱ የጥቅሉን SHA-256 ያረጋግጣል። ኮዱን በግል ፎልደር ያዘጋጃል። አዲስ migration ካለ ከማስኬዱ በፊት በ`.tailor-deploy/before-*.json.gz` ውስጥ የDjango መረጃ ቅጂ ያስቀምጣል። ይህ ቅጂ የሙሉ MariaDB ምትኬ ምትክ አይሆንም። የመግቢያ ገጹን ከፈተሸ በኋላ አዲሱን ኮድ ያነቃል፣ ለPassenger የዳግም ማስነሻ ምልክት ይሰጣል። የአሁኑንና ቀድሞውን ጥቅል ያስቀምጣል። የግል መረጃ ቅጂዎቹን በደህና አስቀምጥና የዲስክ ቦታህን አልፎ አልፎ ፈትሽ።

## 10. ካልዘመነ መጀመሪያ የምታየው

```bash
cd "$HOME/tailorhubmysql"
python auto_deploy.py status
tail -n 30 .tailor-deploy/deploy.log
```

| ያየኸው መልዕክት | የምታደርገው |
|---|---|
| `waiting for a successful main run` | በGitHub Actions ላይ የመጨረሻውን `main` push ፈትሽ። እስኪያልቅ ጠብቅ። ከወደቀ መጀመሪያ ስህተቱን አስተካክል። |
| `no merged PR artifact` | የመጨረሻው push ከPR ከመጣ የ`main` ፈተናውን **Re-run all jobs** በል። ቀጥታ push ከሆነ ቀጣዩን ለውጥ በPR አዋህድ። |
| `Artifact expired` | ጥቅሉ ለ14 ቀን ይቀመጣል። በGitHub ላይ የመጨረሻውን የተዋሃደ `main` ፈተና **Re-run all jobs** በል። |
| `GitHub HTTP 401`፣ `403` ወይም `404` | workflow መኖሩን፣ የtoken ጊዜውንና Actions Read-only ፈቃዱን ፈትሽ። token ስትቀይር ደረጃ 3 እና 5 ድገም። ሁለተኛ Cron Job አትፍጠር። |
| `paused` | በmigration ወይም በመግቢያ ገጽ ፈተና ላይ ችግር ካጋጠመ ራሱን ያቆማል። የመጨረሻውን ስህተትና ዳታቤዙን ፈትሽ። ችግሩን ከፈታህ በኋላ `resume` አድርግ። |
| Cron አይሠራም | የደረጃ 6 ትዕዛዝ ሙሉ መሆኑን ፈትሽ። ሆስቱ Cron Jobs እና ከሰርቨር ወደ GitHub የHTTPS ግንኙነት መፍቀዱን አረጋግጥ። |
| `deployed` ቢልም ገጹ አልተቀየረም | አንዴ ገጹን እንደገና ክፈት። ካልታየ **Setup Python App → Restart** ተጫን። |

ለእርዳታ ስትጠይቅ የስህተቱን አጭር መልዕክት ብቻ አጋራ። የሱቅ መረጃ፣ token፣ `.env`፣ `access.json` ወይም ሙሉ log አትላክ።
