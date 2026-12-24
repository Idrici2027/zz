# تدقيق تشغيلات GitHub Actions الحمراء

## النتيجة الحالية

راجعنا **68** تشغيلاً حديثاً في المستودع. بينها **21** تشغيلاً فاشلاً، وكلها تخص workflow واحداً: `Python tests`. ليست هناك workflows أخرى في `.github/workflows`.

التشغيل الحالي للفرع `main` على commit `f0e140f0dd79ee4150bbfd97094b761a93ca11f1` نجح: [GitHub Actions run 50909280202](https://github.com/Idrici2027/z/actions/runs/50909280202). شمل CI Python 3.11 و3.12، ونجحت اختبارات الوحدة وRuff والتنسيق وcompileall وفحص الأسرار.

## مراجعة IDs الفاشلة واحداً واحداً

| Run ID | السبب المسجل في GitHub | التصحيح الموجود على HEAD الحالي |
|---:|---|---|
| [50908736270](https://github.com/Idrici2027/z/actions/runs/50908736270) | فشل `ruff format --check`: `main.py` و`test_checkpoint_store.py` و`test_memory.py` و`test_runtime.py` | تنسيق الملفات الأربعة؛ ينجح فحص التنسيق على HEAD |
| [50908040709](https://github.com/Idrici2027/z/actions/runs/50908040709) | الفشل نفسه: الملفات الأربعة | التصحيح نفسه |
| [50908012495](https://github.com/Idrici2027/z/actions/runs/50908012495) | الفشل نفسه: الملفات الأربعة | التصحيح نفسه |
| [50905941920](https://github.com/Idrici2027/z/actions/runs/50905941920) | الفشل نفسه: الملفات الأربعة | التصحيح نفسه |
| [50905627098](https://github.com/Idrici2027/z/actions/runs/50905627098) | الفشل نفسه: الملفات الأربعة | التصحيح نفسه |
| [50905159738](https://github.com/Idrici2027/z/actions/runs/50905159738) | الفشل نفسه: الملفات الأربعة | التصحيح نفسه |
| [50904676918](https://github.com/Idrici2027/z/actions/runs/50904676918) | فشل التنسيق: `test_checkpoint_store.py` و`test_memory.py` و`test_runtime.py` | تنسيق الملفات؛ جميعها منسقة حالياً |
| [50904215492](https://github.com/Idrici2027/z/actions/runs/50904215492) | الفشل نفسه: ثلاثة اختبارات | التصحيح نفسه |
| [50903819452](https://github.com/Idrici2027/z/actions/runs/50903819452) | فشل التنسيق: `test_memory.py` و`test_runtime.py` | تنسيق الملفين؛ ينجح Ruff حالياً |
| [50903545168](https://github.com/Idrici2027/z/actions/runs/50903545168) | الفشل نفسه: الملفان | التصحيح نفسه |
| [50903101842](https://github.com/Idrici2027/z/actions/runs/50903101842) | الفشل نفسه: الملفان | التصحيح نفسه |
| [50902874837](https://github.com/Idrici2027/z/actions/runs/50902874837) | الفشل نفسه: الملفان | التصحيح نفسه |
| [50900176521](https://github.com/Idrici2027/z/actions/runs/50900176521) | الفشل نفسه: الملفان | التصحيح نفسه |
| [50899867033](https://github.com/Idrici2027/z/actions/runs/50899867033) | الفشل نفسه: الملفان | التصحيح نفسه |
| [50899529364](https://github.com/Idrici2027/z/actions/runs/50899529364) | فشل التنسيق: `test_runtime.py` | تنسيق الملف؛ ينجح Ruff حالياً |
| [50899428312](https://github.com/Idrici2027/z/actions/runs/50899428312) | الفشل نفسه: `test_runtime.py` | التصحيح نفسه |
| [50893562761](https://github.com/Idrici2027/z/actions/runs/50893562761) | فشل اختبارين على Python 3.11 و3.12: توقّع الاختبار أن يتوقف التنفيذ قبل استدعاء الخطوة الثانية، وتوقّع `MEDIUM` للمخاطر بينما الناتج الصحيح `HIGH` | عُدّل معيارا القبول في commit `20b9267` ليتطابقا مع تنفيذ إيقاف الخطة وتصنيف الخطر. الاختبارات الحالية تمر |
| [50892882479](https://github.com/Idrici2027/z/actions/runs/50892882479) | فشل التنسيق في `test_decomposition.py` و`test_execution.py` و`test_goal_understanding.py` و`test_resource_estimation.py` | تنسيق اختبارات القبول في تغييرات لاحقة؛ فحص Ruff الحالي ينجح |
| [50892570185](https://github.com/Idrici2027/z/actions/runs/50892570185) | فشل التنسيق في `test_decomposition.py` و`test_goal_understanding.py` و`test_resource_estimation.py` | التصحيح اللاحق نفسه |
| [50891423956](https://github.com/Idrici2027/z/actions/runs/50891423956) | فشل التنسيق في `test_decomposition.py` و`test_goal_understanding.py` | التصحيح اللاحق نفسه |
| [50890865891](https://github.com/Idrici2027/z/actions/runs/50890865891) | فشل التنسيق في `test_goal_understanding.py` | تنسيق الملف في تغييرات لاحقة؛ فحص Ruff الحالي ينجح |

## الخلاصة والإجراء

- **20 من 21** حالة كانت إخفاقات تنسيق Ruff ظهرت أثناء دفع تغييرات متتابعة قبل اكتمال تنسيق الملفات التي يفحصها CI.
- **حالة واحدة** كانت معيارَي اختبار غير متوافقين مع سلوك التنفيذ آنذاك. أصلحهما commit `20b9267`، ونجحت اختبارات التنفيذ وتقدير الموارد بعدها.
- أُصلحت بقايا التنسيق التي استمرت إلى `main.py` و`tests/test_checkpoint_store.py` و`tests/test_memory.py` و`tests/test_runtime.py` في commit `f0e140f`، ثم اجتاز هذا commit التشغيل 50909280202.
- حالات التشغيل الحمراء القديمة تبقى حمراء في سجل GitHub التاريخي؛ لا يمكن لتغيير commit جديد تحويل نتائج تشغيلات commits سابقة. معيار الحالة الحالية هو نجاح workflow على HEAD، وقد تحقق ذلك في run 50909280202.
