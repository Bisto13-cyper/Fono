# فونو (Fono)

فونو مساحة عمل معرفية محلية (local-first) بتشتغل على جهازك انت، وكل حاجة بتكتبها
بتفضل ملفات عادية في فولدر انت اللي اخترته. مفيش سيرفر بره، ومفيش قاعدة بيانات
بتخبي المحتوى بتاعك: الملفات هي المصدر الأساسي، وقاعدة بيانات SQLite مجرد خريطة
بتوصف الملفات دي علشان فونو يعرف يعرضها بسرعة.

> الملفات بتاعتك تقدر تفتحها بأي برنامج تاني، من غير فونو.

---

## إيه اللي موجود في النسخة دي

النسخة دي بتغطي **Phase 0 + Phase 1** من خطة المنتج:

- **Phase 0 — التصميم:** عقد الـ API كامل، مخطط قاعدة البيانات (ERD)، استراتيجية
  الـ migrations، قواعد ربط الملفات بالصفحات، وملاحظات الـ wireframes للديسكتوب
  والموبايل. كله في فولدر `docs/`.
- **Phase 1 — مدير الملفات:** سيرفر FastAPI محلي، اختيار الـ Vault والتحقق منه،
  SQLite مع migrations، فحص أولي للملفات (metadata بس، مفيش قراءة لمحتوى أي ملف)،
  عرض الملفات والفولدرات مع pagination وترتيب، شجرة فولدرات lazy، وإنشاء/تعديل
  اسم/نقل/نسخ/حذف للمهملات/استرجاع/حذف نهائي، وواجهة ويب متوافقة مع الموبايل.

اللي مش موجود لسه: المحرر (Markdown / CSV / HTML)، البحث، الوسوم، والمزامنة مع
Notion وGoogle Sheets. دول Phase 2 و3 و4.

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

## اللي جاي في Phase 2

- محرر Markdown مع معاينة مباشرة وحفظ تلقائي.
- محرر CSV بجدول.
- محرر HTML مع معاينة معزولة (sandboxed iframe).
- محرر نص/JSON عادي.
- عرض الصور وإدراج المرفقات.
- كشف تغيّر الملف من بره فونو وقت التعديل (conflict check).
- أزرار مناسبة للموبايل جوه المحرر.
- رفع الملفات من المتصفح مع معالجة التعارض.

---

## الترخيص

مشروع شخصي لصاحبه؛ مفيش ترخيص مفتوح محدد لحد الآن.
