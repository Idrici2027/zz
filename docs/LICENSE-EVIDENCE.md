# أدلة تراخيص الاعتماديات المباشرة

تستند هذه الملاحظات إلى مصدر upstream رسمي للإصدار أو commit المحدد. تعرّف ترخيص الحزمة نفسها فقط؛ لا تنسب تلقائيًا الترخيص ذاته إلى اعتمادياتها المتعدية أو الملفات المولدة أو المكتبات الأصلية المضمّنة.

| المكوّن | الإصدار/المرجع | SPDX أو النتيجة | الدليل الرسمي | ملاحظة النطاق |
|---|---|---|---|---|
| CPython | 3.12.3 | `PSF-2.0` | [LICENSE عند v3.12.3](https://raw.githubusercontent.com/python/cpython/v3.12.3/LICENSE): “Python software and documentation are licensed under the Python Software Foundation License Version 2.” | ترخيص Python نفسه؛ لا يثبت وحده الإصدار الذي سيُحزم فعليًا قبل اكتمال بناء p4a، ولا يغطي مكونات أخرى |
| Kivy | 2.3.1 | `MIT` | [LICENSE عند 2.3.1](https://raw.githubusercontent.com/kivy/kivy/2.3.1/LICENSE) | الحزمة نفسها؛ المكونات المتعدية/الأصلية تحتاج جردًا منفصلًا |
| python-for-android | `58d21141f17c889bf8585f5665921d72028f8831` مع patch محلي متعقب | `MIT` للمصدر upstream | [LICENSE عند commit المثبت](https://github.com/kivy/python-for-android/blob/58d21141f17c889bf8585f5665921d72028f8831/LICENSE) | يعيد patch محلي تطبيق إصلاح venv/pip؛ ترخيص أداة التغليف لا يحدد تراخيص محتوى APK الناتج |
| Buildozer | 1.5.0 | `MIT` | [LICENSE عند الوسم 1.5.0](https://raw.githubusercontent.com/kivy/buildozer/1.5.0/LICENSE) | أداة بناء |
| Cython | 3.3.2 | `Apache-2.0` | [LICENSE.txt عند الوسم 3.3.2](https://raw.githubusercontent.com/cython/cython/3.3.2/LICENSE.txt) | أداة بناء فقط |
| setuptools | 84.2.1 | `MIT` | [صفحة PyPI للإصدار 84.2.1](https://pypi.org/project/setuptools/84.2.1/) | بيانات الإصدار الرسمية تعرض MIT؛ لا تغطي تبعيات اختيارية منفصلة |
| Ruff | 0.11.4 | `MIT` | [LICENSE عند الوسم 0.11.4](https://raw.githubusercontent.com/astral-sh/ruff/0.11.4/LICENSE) | أداة CI، لا تدخل APK؛ upstream يذكر تراخيص إضافية لمكونات طرف ثالث في إشعاراته |
| Android SDK Platform | API 27 revision 3 | `NOASSERTION` | [مستودع Android الرسمي](https://dl.google.com/android/repository/repository2-1.xml) يربط `platforms;android-27` باتفاقية `android-sdk-license` | الاتفاقية ترخيص تعاقدي للأداة، وليست تعبير SPDX موحدًا؛ لا يُخترع معرف SPDX |
| Android NDK | r28c / 28.2.13676358 | `NOASSERTION` | [صفحة تنزيل NDK الرسمية](https://developer.android.com/ndk/downloads) | التوزيعة تجمع مكونات متعددة قد تخضع لتراخيصها المفتوحة الخاصة؛ لا يوجد تعبير واحد موثق للتوزيعة كلها في هذا الجرد |

يُولد [SBOM المباشر بصيغة SPDX 2.3](direct-dependencies.spdx.json) بواسطة أداة Python في `tools/generate_direct_sbom.py`. يغطي تسعة مكونات معلنة مباشرة فقط. لم يُنتج APK، لذلك لا يشمل dependency closure الفعلي أو المكونات الأصلية/المولدة أو شيفرة إضافية قد تدخل الحزمة. يجب استبداله/استكماله بتحليل artifacts بعد بناء ناجح.
