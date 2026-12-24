# بناء التطبيق وتثبيته على J7 Prime

1. ارفع محتويات هذا المجلد إلى مستودعك على GitHub (بما فيها المجلد المخفي `.github`) على الفرع `main`.
   قبل البناء: في المستودع افتح **Settings** ثم **Secrets and variables** ثم **Actions**،
   وأضف سراً باسم `IDRICI_API_KEY` بنفس قيمته في إعدادات خدمتك على Render.
2. افتح تبويب **Actions** ثم **Build Z AI Android APK** ثم **Run workflow**.
3. انتظر انتهاء البناء. المرة الأولى طويلة.
4. نزّل `agent-z-android-apk` من قسم **Artifacts**، وفك الضغط.
5. افتح ملف APK على الهاتف واسمح بالتثبيت من مصادر غير معروفة.

إذا فشل البناء: نزّل `agent-z-android-build-diagnostics` وأرسل `build-android.log`.
إذا ثبت التطبيق ثم أغلق أو ظهر خطأ: أرسل لقطة شاشة للخطأ.
