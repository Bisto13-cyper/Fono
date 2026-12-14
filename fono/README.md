# فونو (Fono)

فونو مساحة عمل معرفية محلية (local-first) بتشتغل على جهازك انت، وكل حاجة بتكتبها
بتفضل ملفات عادية في فولدر انت اللي اخترته. مفيش سيرفر بره، ومفيش قاعدة بيانات
بتخبي المحتوى بتاعك: الملفات هي المصدر الأساسي، وقاعدة بيانات SQLite مجرد خريطة
بتوصف الملفات دي علشان فونو يعرف يعرضها بسرعة.

> الملفات بتاعتك تقدر تفتحها بأي برنامج تاني، من غير فونو.

---

## تشغيل فونو على جهازك (0.5.0)

المطلوب: Python 3.10 أو أحدث. مفيش Node، مفيش build step، مفيش CDN، ومفيش
احتياج إنترنت: الواجهة ملفات ES modules عادية بيخدمها نفس السيرفر.

```bash
# مرة واحدة
python3 -m venv .venv
. .venv/bin/activate            # على ويندوز: .venv\Scripts\activate
pip install -r requirements.txt

# كل مرة
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

بعد كده افتح http://127.0.0.1:8000 واختار فولدر يبقى الـ Vault بتاعك.

على PowerShell نفس الأوامر زي ما هي؛ على CMD استخدم
`.venv\Scripts\activate.bat` بدل سطر التفعيل الأول.

- السيرفر بيسمع على 127.0.0.1 بس، يعني مش متاح من جهاز تاني.
- البيانات في `~/.local/share/fono` على لينكس، و`~/Library/Application Support/fono`
  على ماك، و`%APPDATA%\fono` على ويندوز. تقدر تغيّرها بـ `FONO_DATA_DIR`.
- ملفاتك بتفضل مكانها. فونو بيحتفظ بفولدر `.fono/` جوه الـ Vault للفهرس
  والقوالب والنسخ الاحتياطية والسلة.
- الإعدادات المهمة: `FONO_DATA_DIR`، و`FONO_WATCH` (صفر بيقفل المتابعة)،
  و`FONO_WATCH_INTERVAL` (بالثواني)، وبيانات التكامل من القسم اللي فوق.
- الاختبارات: `pip install -r requirements-dev.txt` وبعدها `python -m pytest`
  من فولدر `backend` (218 اختبار).

### النسخ الاحتياطي والاستعادة

زرار **Backup & restore** في الشريط الجانبي بيعمل نسخة احتياطية (جوه
`.fono/backups` أو في فولدر تختاره)، وبيتحقق من نسخة، وبيستعيد نسخة في فولدر
تختاره. النسخة فيها manifest فيه checksums ونسخة متسقة من قاعدة البيانات ونسخة
من كل الملفات. والاستعادة فوق الـ Vault المفتوح محتاجة تأكيد صريح.

ولو قاعدة البيانات نفسها باظت أو اتمسحت، الملفات هي الأصل:
`POST /api/recovery/rebuild-database` بيحرّك القاعدة القديمة على جنب ويبني
واحدة جديدة، وبعدها فتح الـ Vault بيعيد فحص كل الملفات.

### الكيبورد

`Ctrl+K` (أو `Cmd+K` على ماك) بيفتح command palette: كل الأوامر وكل الشاشات
وكل الصفحات. الأسهم للتنقل، Enter للتنفيذ، Escape للقفل.


## التكامل مع Notion و Google Sheets (0.4.0)

التكامل اختياري، وفونو عمره ما بيطلب منك تحط توكن جوه التطبيق. انت بتعمل
البيانات بنفسك مرة واحدة، وفونو بس بيقولك لقاها ولا لأ.

### Notion

1. افتح https://www.notion.so/my-integrations واعمل Integration جديدة نوعها
   **Internal**.
2. انسخ **Internal Integration Secret**.
3. في Notion افتح الصفحة اللي عايز تستوردها، اختار **… → Connections** وضيف
   الـ integration بتاعتك. من غير الخطوة دي Notion بيرد 404 على الصفحة.
4. حط السر في متغير البيئة `FONO_NOTION_TOKEN`، أو اعمل ملف
   `integrations.json` في فولدر بيانات فونو فيه
   `{"notion": {"token": "…"}}`.
5. اعمل إعادة تشغيل لفونو وافتح **Integrations**: المفروض يكتب *Configured*.

فولدر بيانات فونو: `~/.local/share/fono` على لينكس،
`~/Library/Application Support/fono` على ماك، `%APPDATA%\fono` على ويندوز.

### Google Sheets

1. افتح https://console.cloud.google.com/ واعمل مشروع جديد (أو اختار مشروع).
2. فعّل **Google Sheets API** و**Google Drive API**.
3. جهّز شاشة الـ OAuth consent (External و Testing) وضيف حسابك كـ test user.
4. اعمل **OAuth client credentials → Desktop app**، وانسخ الـ client id
   والـ client secret.
5. اعمل refresh token مرة واحدة، بالـ scopes دي:
   `https://www.googleapis.com/auth/spreadsheets` و
   `https://www.googleapis.com/auth/drive.readonly`.
6. حط التلات قيم في `FONO_GOOGLE_CLIENT_ID` و`FONO_GOOGLE_CLIENT_SECRET`
   و`FONO_GOOGLE_REFRESH_TOKEN`، أو تحت `"google"` في `integrations.json`.
7. اعمل إعادة تشغيل لفونو وافتح **Integrations**.

ملف `integrations.json` مكانه بره الـ Vault وبره الريبو، فمش هيتعمله commit.
متزقش أي توكن في ملف جوه الـ Vault.

### الأزرار بتعمل إيه

**Import** بيجيب صفحة Notion كـ Markdown، وبينسخ الصور في `assets/`، وبيقوالك
أي block ماعرفش يحوّله. **Export** دايمًا بيعمل صفحة Notion جديدة. استيراد
الشيت بيكتب ملف CSV، وتصدير الـ CSV بيضيف صفوف للشيت، أو بيستبدله بعد ما توافق
فقط، والقيم القديمة بتتحفظ في سجل العملية. وأي استبدال لملف محلي بياخد نسخة
احتياطية في `.fono/backups/`.


## الصفحات والوسوم والروابط والبحث (0.3.0)

- **ابحث في كل حاجة** من الصندوق اللي فوق (`Ctrl/Cmd+K`): العناوين، ومحتوى
  الماركداون والنصوص، وخلايا الـ CSV، والوسوم، والمسارات. النتيجة بتوريك الكلمة
  اللي اتطابقت جوه النص ومعاها مسار الملف.
- **فلاتر**: الفولدر الحالي، ونوع الملف، وآخر 7 أو 30 أو 365 يوم، والوسوم.
- **الصفحة** ليها عنوان وأيقونة وغلاف اختياريين، وبتظهر في بانل جانبي فيه
  الوسوم والصفحات الفرعية واللينكات الجاية والرايحة. أي فولدر فيه `index.md`
  بيبقى صفحة واحدة.
- **الوسوم** بتتقرأ من `tags: [a, b]` في أول الملف، وتقدر تضيف وسم من جوه فونو.
- **المفضلة** و**الأخيرة** في الشريط الجانبي.
- **القوالب** في `.fono/templates`، واستخدم زرار **From template**.
- **الفهرس بيحدّث نفسه**: فيه متابعة بتشوف أي تغيير بيحصل من بره فونو كل كام
  ثانية. ولو حسّيت إن فيه حاجة غلط، اضغط **Rebuild index** في الشريط الجانبي.


## إيه اللي موجود في النسخة دي

النسخة دي بتغطي **Phase 0 + Phase 1 + Phase 2** من خطة المنتج:

- **Phase 0 — التصميم:** عقد الـ API كامل، مخطط قاعدة البيانات (ERD)، استراتيجية
  الـ migrations، قواعد ربط الملفات بالصفحات، وملاحظات الـ wireframes للديسكتوب
  والموبايل. كله في فولدر `docs/`.
- **Phase 1 — مدير الملفات:** سيرفر FastAPI محلي، اختيار الـ Vault والتحقق منه،
  SQLite مع migrations، فحص أولي للملفات (metadata بس، مفيش قراءة لمحتوى أي ملف)،
  عرض الملفات والفولدرات مع pagination وترتيب، شجرة فولدرات lazy، وإنشاء/تعديل
  اسم/نقل/نسخ/حذف للمهملات/استرجاع/حذف نهائي، وواجهة ويب متوافقة مع الموبايل.

- **Phase 2 — المحررات:** محرر Markdown مع معاينة مباشرة (Edit / Split / Preview)،
  حفظ تلقائي بحالة واضحة، كشف تغيّر الملف من بره فونو مع شاشة تعارض، محرر جدول CSV
  (إضافة/تسمية/ترتيب/حذف صفوف وأعمدة، فلترة، استيراد وتصدير)، محرر HTML مع معاينة
  معزولة، محرر JSON، محرر نص عادي، معاينة صور، وإدراج صورة في صفحة Markdown.

اللي مش موجود لسه: البحث، الوسوم، الروابط الداخلية، والقوالب (Phase 3)، والمزامنة
مع Notion وGoogle Sheets (Phase 4).

---

## المتطلبات

- **Python 3.10 أو أحدث** (متجرب على 3.10 و3.11 و3.12)
- متصفح حديث (Chrome أو Edge أو Safari أو Firefox)
- مفيش حاجة تانية: مفيش Node ولا npm ولا قاعدة بيانات تتنزل لوحدها

اتأكد من نسخة بايثون:

```bash
python3 --version
```

على ويندوز:

```powershell
py --version
```

---

## التشغيل على ويندوز

افتح **PowerShell** في فولدر المشروع:

```powershell
cd C:\Users\<اسمك>\fono
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

لو PowerShell رفض تشغيل سكربت التنشيط، نفّذ السطر ده مرة واحدة في نفس النافذة
وبعدين كرر أمر التنشيط:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

أو استخدم **Command Prompt** بدل PowerShell:

```bat
cd C:\Users\<اسمك>\fono
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

---

## التشغيل على ماك

افتح **Terminal** في فولدر المشروع:

```bash
cd ~/fono
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

لو `python3` نسخة قديمة، نزّل نسخة حديثة من [python.org](https://www.python.org/downloads/macos/)
وبعدين استخدم `python3.12 -m venv .venv`.

---

## أول تشغيل

1. افتح المتصفح على: **http://127.0.0.1:8000**
2. هتلاقي شاشة بتطلب منك مسار فولدر الـ Vault.
3. اعمل فولدر الأول (مش فونو اللي بيعمله):
   - **ويندوز:** كليك يمين في المكان اللي تحبه → جديد → مجلد → سمّيه `FonoVault`
   - **ماك:** في Finder → File → New Folder → سمّيه `FonoVault`
4. الصق المسار الكامل في الخانة:
   - ويندوز: `C:\Users\<اسمك>\Documents\FonoVault`
   - ماك: `/Users/<اسمك>/Documents/FonoVault`
5. اضغط **Open this folder**.

فونو بيعمل جوه الفولدر ده فولدر مخفي اسمه `.fono` فيه قاعدة البيانات والمهملات
والنسخ الاحتياطية. الملفات بتاعتك بتفضل زي ما هي بره `.fono`.

لو حبيت تغيّر الـ Vault بعد كده: من الشريط الجانبي اضغط **Change Vault**.

---

## إعدادات اختيارية

كل الإعدادات دي اختيارية وبتتظبط بمتغيرات بيئة قبل تشغيل السيرفر:

| المتغير | الافتراضي | وظيفته |
| --- | --- | --- |
| `FONO_HOST` | `127.0.0.1` | عنوان التشغيل. سيبها زي ما هي علشان فونو يفضل محلي |
| `FONO_PORT` | `8000` | البورت |
| `FONO_DATA_DIR` | `~/.fono` | مكان ملف الإعدادات اللي بيفتكر الـ Vault المفتوح |
| `FONO_TRASH_RETENTION_DAYS` | `30` | عدد أيام بقاء الملف في المهملات |
| `FONO_SCAN_ON_OPEN` | `1` | فحص الـ Vault أول ما يتفتح |
| `FONO_EXTRA_ORIGINS` | فاضي | origins إضافية مسموح لها (للتطوير بس) |

مثال على ماك:

```bash
FONO_PORT=8100 uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8100
```

مثال على ويندوز PowerShell:

```powershell
$env:FONO_TRASH_RETENTION_DAYS = "60"
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

---

## تشغيل الاختبارات

```bash
pip install -r requirements-dev.txt
pytest
```

الاختبارات بتغطي أمان المسارات، وكل عمليات الملفات، والـ API، وفحص الملفات من
بره فونو. عدد الاختبارات الحالي: **105** كلهم ناجحين.

---

## استكشاف المشاكل

| المشكلة | الحل |
| --- | --- |
| `uvicorn: command not found` | البيئة الافتراضية مش مفعّلة. فعّلها تاني بالأمر اللي فوق |
| `Address already in use` | البورت 8000 مشغول. جرّب `--port 8100` |
| «That folder does not exist» | الفولدر مش موجود فعلًا؛ اعمل الفولدر الأول وبعدين الصق المسار |
| «That folder is not writable» | صلاحيات الفولدر. جرّب فولدر في Documents بدلًا منه |
| «The Vault folder is not available» | الـ Vault على فلاشة أو درايف اتفصل. وصّله تاني واضغط **Try again** |
| ملفات ظهرت أو اتغيرت من بره فونو | من الشريط الجانبي اضغط **Rescan Vault** |

---

## هيكل المشروع

```
fono/
├── README.md                  ← الملف ده (عربي)
├── README.en.md               ← نسخة إنجليزية
├── CHANGELOG.md
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
├── docs/
│   ├── api-contract.md        ← عقد الـ API بالتفصيل
│   ├── erd.md                 ← جداول قاعدة البيانات
│   ├── migrations.md          ← استراتيجية الـ migrations
│   ├── file-page-mapping.md   ← قواعد ربط الملف بالصفحة
│   ├── wireframes.md          ← ملاحظات تصميم الديسكتوب والموبايل
│   ├── decisions.md           ← القرارات المتخذة في v1
│   └── verification.md        ← إثبات إن كل حاجة اشتغلت فعلًا
├── backend/
│   ├── requirements.txt
│   └── app/
│       ├── main.py            ← نقطة تشغيل FastAPI
│       ├── core/              ← الإعدادات، أمان المسارات، فحص الـ origin
│       ├── db/                ← الاتصال، النماذج، الـ migrations
│       ├── api/               ← الراوترات والـ schemas
│       ├── services/          ← منطق الـ Vault والملفات والفحص
│       └── tests/             ← pytest
└── frontend/
    ├── index.html
    ├── assets/css/            ← base / layout / components
    └── src/                   ← api, state, file-manager, components, pages
```

---

## الأمان — إيه اللي فونو بيعمله فعلًا

- السيرفر بيسمع على `127.0.0.1` بس، مش على الشبكة.
- كل مسار بيتحقق منه ضد جذر الـ Vault: `..` مرفوض، والمسارات المطلقة مرفوضة،
  والـ symlink اللي بيخرج بره الـ Vault مرفوض.
- الـ symlinks مش بتتفحص ولا بتتتبع خالص.
- الكتابة بتم عن طريق ملف مؤقت وبعدين استبدال ذري (atomic replace).
- الحذف بيروح المهملات الأول؛ الحذف النهائي محتاج تأكيد صريح (`confirm: true`).
- الطلبات اللي بتغيّر حاجة (POST/PATCH/DELETE) بترفض لو جاية من origin غريب.
- فونو مش بينفّذ أي HTML أو JavaScript موجود في الـ Vault.

---

## قرارات v1

التفاصيل في `docs/decisions.md`:

1. **Vault واحد نشط** في النسخة دي.
2. **`index.md`** هو المعيار للصفحة المبنية على فولدر.
3. **مفيش رفع ملفات من المتصفح** في v1؛ ضيف الملفات بمتصفح الملفات بتاع النظام
   وبعدين **Rescan Vault**.
4. **المهملات 30 يوم** بشكل افتراضي، ومفيش حذف تلقائي.
5. اختيار جدول الـ CSV متأجل لـ Phase 2.

---

## المحررات — إزاي تستخدمها

افتح أي ملف من القايمة (دبل كليك أو من قائمة ⋮ ← Open) وهيفتح في المحرر:

- **Markdown:** الأوضاع Edit / Split / Preview. أزرار التنسيق (B / I / H2 / List /
  Todo / Quote / Link / Image) موجودة علشان الموبايل ملهوش مفاتيح `**`.
- **الحفظ:** تلقائي بعد ثانية وشوية من آخر كتابة، والحالة بتظهر جنب اسم الملف:
  «All changes saved» أو «Unsaved changes» أو «Saving…». و`Ctrl/Cmd + S` بيحفظ فورًا.
- **لو الملف اتغيّر من بره فونو:** لو مفيش تعديلات عندك، المحرر بيعيد التحميل لوحده.
  لو عندك تعديلات، هيظهر شريط أحمر فيه اختيارين: «Reload from disk» أو
  «Save mine anyway». مفيش كتابة فوق شغل حد تاني من غير ما تختار.
- **CSV:** جدول حقيقي. أضف صف/عمود، غيّر اسم العمود من الهيدر، رتّب من قائمة العمود
  ⋮، فلتر من مربع الفلتر، واستورد أو صدّر نسخة. الخلايا اللي فيها فاصلة أو سطر جديد
  بتتحفظ زي ما هي (بين قوسين `"..."`).
- **HTML:** كود + معاينة في إطار معزول (sandbox) من غير صلاحية تشغيل سكربتات،
  فالـ JavaScript اللي في الملف مش بيشتغل ومش بيوصل لحاجة في فونو.
- **إدراج صورة:** زر Image في محرر Markdown بيرفع الصورة جنب الصفحة في فولدر
  `assets/` وبيدرج السطر `![name](assets/name)` مكان المؤشر.
- **JSON:** بيقولك لو الملف صالح، وفيه زر Format.

## اللي جاي في Phase 3

- بيانات الصفحة (عنوان، أيقونة، غلاف) والصفحات المبنية على فولدر.
- الصفحات الفرعية والوسوم والمفضلة والحديثة والقوالب.
- الروابط الداخلية والـ backlinks.
- بحث شامل بـ SQLite FTS5.
- مراقب ملفات (file watcher) لمزامنة التغييرات الخارجية فورًا.

---

## إثبات إن كل حاجة شغالة

في فولدر `scripts/` فيه سكربتين بيجربوا الـ API الحقيقي ويطبعوا كل طلب وردّه
(محتاجين السيرفر شغال + `pip install -r requirements-dev.txt`):

```bash
python scripts/verify_api.py --base-url http://127.0.0.1:8000 --vault /tmp/fono-verify
python scripts/verify_content.py --base-url http://127.0.0.1:8000 --vault /tmp/fono-content
```

ونتيجة آخر تشغيل مسجلة بالتفصيل في `docs/verification.md`.

## الترخيص

مشروع شخصي لصاحبه؛ مفيش ترخيص مفتوح محدد لحد الآن.
