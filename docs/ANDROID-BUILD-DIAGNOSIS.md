# تشخيص بناء Android

## نطاق الفحص

أُجري الفحص على checkout نظيف من `main` عند الالتزام:

```text
a5f4ae04122004f47f954c1c23fd125ff0216843
```

إعداد البناء المطلوب في `buildozer.spec` هو Buildozer 1.5.0، Cython 3.3.2، setuptools 84.2.1، CPython/hostpython 3.12.3، Kivy 2.3.1، Android API/minAPI 27، NDK r28c، وp4a commit `58d21141f17c889bf8585f5665921d72028f8831`.

## النتيجة الفعلية في بيئة الفحص

| الفحص | النتيجة |
|---|---|
| Python | 3.12.3 |
| Buildozer | ثُبّت مؤقتًا بإصدار 1.5.0 داخل `.venv-build` |
| Kivy | غير مثبت في بيئة Python الحالية، ولم يصل البناء إلى تثبيت runtime |
| Cython | 3.3.2 ثُبّت بنجاح داخل `.venv-build` |
| Java compiler | `javac` غير موجود؛ Buildozer توقف عند فحص المتطلبات |
| Android SDK / `sdkmanager` | غير موجود |
| Android NDK | غير موجود |
| `adb` / `avdmanager` | غير موجود |
| APK | لم يُنتج |

### محاولة 2026-12-21

بعد تثبيت أدوات البناء المقيدة وتشغيل:

```text
timeout --signal=TERM --kill-after=60s 20m buildozer -v android debug
```

توقف Buildozer قبل تنزيل أو تجميع Android عند:

```text
# Search for Java compiler (javac)
# Java compiler (javac) not found, please install it.
BUILD_EXIT_STATUS=1
```

السجل الكامل محفوظ في `build-android.log`، وسياق الإعداد في `build-context.json`. لذلك لا يمكن نسبة التأخر السابق إلى مرحلة native ARM64 محددة من هذه البيئة، ولا يمكن التقاط log native صادق هنا. هذا عائق بيئي مثبت، وليس دليلًا على أن API 27 أو NDK r28c غير متوافقين.

## ما الذي يفسر التأخر السابق مبدئيًا؟

السجل المتاح في نقطة البداية يقول إن البناء توقف أثناء تجميع اعتماد ARM64 الأصلي، لكنه لا يحتوي log كاملًا يثبت أي حزمة أو أمر أو مدة. الاحتمالات التقنية القابلة للاختبار هي: بناء أولي من الصفر لـCPython/Kivy والتبعيات الأصلية، تعدد معماريات ARM64 وARMv7، أو عدم وجود cache. لا يجوز اختيار أحدها كسبب نهائي قبل إعادة تشغيل نظيفة مع سجل كامل وقياس زمني لكل مرحلة.

## خطة إعادة الإنتاج المعتمدة

1. تجهيز runner Linux يحتوي Android SDK وBuild Tools وNDK r28c وJava المناسبين، مع تثبيت الأدوات المقيدة في `requirements-build.txt` داخل بيئة معزولة.
2. تشغيل `python3 tools/build_snapshot.py --output build-context.json` وحفظ نسخة من `buildozer.spec` ونسخ الأدوات.
3. تنفيذ بناء واحد من checkout نظيف مع سجل كامل، وفرض مهلة تشغيل معلنة بدل ترك العملية بلا نهاية:

   ```sh
   timeout --signal=TERM --kill-after=60m 90m \
     buildozer -v android debug 2>&1 | tee build-android.log
   ```

4. عند الفشل، تحديد آخر أمر/مرحلة ومدة الانتظار وحجم الذاكرة، دون ترقية عشوائية للإصدارات.
5. عند النجاح، فحص APK بـ`apkanalyzer` أو `aapt dump badging`، حساب SHA-256، استخراج الملفات الأصلية، ثم إنشاء SBOM على مستوى artifact.
6. لا تُسجل أي نتيجة توافق مع SM-G610F إلا بعد التثبيت والتشغيل على الجهاز الفعلي وتوثيق Android/ABI/الذاكرة والسجلات.

## الحكم الحالي

- **التشخيص:** BLOCKED بيئيًا أثناء فحص Buildozer الأولي، قبل تنزيل SDK/NDK أو بدء تجميع Android.
- **تغيير الإصدارات:** لم يُجرَ؛ لا يوجد مبرر تقني حالي لتغيير API 27 أو NDK r28c.
- **APK:** غير متاح.
- **الجهاز SM-G610F:** غير متاح للفحص في هذه المهمة.
- **الخطوة التالية:** تشغيل الخطة على runner مجهز، ثم تحديث هذا الملف بسجل البناء الكامل ونتيجته، سواء نجاحًا أو فشلًا.
