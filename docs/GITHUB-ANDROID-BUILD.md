# بناء APK من GitHub Actions

يظهر workflow باسم **Build Z AI Android APK** في تبويب **Actions** للمستودع. افتح workflow واضغط **Run workflow** ثم اختر الفرع `main`. التشغيل يدوي فقط لتجنب إطلاق بناء Android طويل مع كل تغيير برمجي.

يستخدم GitHub-hosted Ubuntu 22.04 runner، وJava 17، وPython 3.12.3، وإصدارات أدوات Buildozer المقيدة في `requirements-build.txt`. يثبت workflow مصدر python-for-android عند commit الموافق لـKivy 2.3.1، ثم يطبق `tools/p4a-pip-venv.patch` لإزالة ترقية pip ذاتية غير مستقرة وتنظيف venv؛ بعدها ينفذ `buildozer -v android debug` وفق `buildozer.spec` ويحفظ سجل البناء وسياق الإعداد.

عند نجاح البناء، يظهر قسم **Artifacts** في صفحة التشغيل مع:

- `agent-z-android-apk`: ملفات APK الناتجة مباشرة.
- `agent-z-android-zip`: ملف ZIP يحتوي APK وSHA-256 وسجل البناء وسياق البناء وإعدادات Buildozer.
- `agent-z-android-build-diagnostics`: سجل البناء والسياق، ويرفعان حتى عند فشل البناء إن توفرت الملفات.

تحتفظ GitHub بالـartifacts مدة 14 يوماً. نزّل `agent-z-android-zip` من أسفل صفحة التشغيل. قد تنزّل GitHub artifact نفسه داخل غلاف ZIP؛ بعد فكّه ستجد `agent-z-android.zip` الذي أنشأه workflow.

هذه حزمة **debug** وليست إصداراً إنتاجياً موقّعاً. نجاح البناء لا يثبت تثبيت التطبيق أو توافقه على Samsung Galaxy J7 Prime؛ يلزم تثبيته وتشغيله على الجهاز لتأكيد ذلك. عند الفشل، نزّل `agent-z-android-build-diagnostics` وراجع آخر مرحلة في `build-android.log`.
