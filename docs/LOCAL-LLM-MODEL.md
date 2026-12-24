# اختيار النموذج المحلي لـ AGENT Z

المرشح الأول للمشروع هو **Qwen2.5-Coder-1.5B-Instruct-GGUF**، بإصدار GGUF وكمية `Q4_K_M`. اختير لأنه نموذج مخصص للبرمجة وإصلاح الكود، وترخيصه Apache-2.0، وملف Q4_K_M المنشور حجمه يقارب 1.12GB.[1]

يدعم النموذج العربية ضمن عائلة Qwen، ويملك سياقًا يصل إلى 32K في بطاقة النموذج. دعمه لـ Tool Calling يعتمد على قالب التشغيل والـruntime. LM Studio يوضح أن النموذج لا ينفذ الأدوات بنفسه؛ هو يطلب استدعاءً، ثم ينفذ التطبيق الأداة ويرسل النتيجة إليه.[2]

هاتف Samsung Galaxy J7 Prime 2 من فئة SM-G610F/العائلة نفسها يملك 3GB RAM ومعالج Exynos 7870 ثماني النوى بسرعة 1.6GHz، ويعمل رسميًا على Android 7 مع ترقية قصوى إلى Android 9 وفق مواصفات الجهاز المنشورة.[3] حجم النموذج وحده لا يثبت قابلية تشغيله على الهاتف. الذاكرة المتبقية، زمن التوليد، الحرارة، ونسخة Android الفعلية يجب قياسها على الجهاز.

## الملفات التي أضيفت

- `agentz/model_catalog.py` يثبت اسم النموذج والرابط والترخيص والحجم المتوقع.
- `tools/download_model.py` ينزل النموذج عند الطلب خارج سجل Git، ويكتب ملفًا مؤقتًا ثم يتحقق من الحجم قبل إعادة التسمية.
- `agentz/local_llm.py` يربط LM Studio أو `llama.cpp` عبر OpenAI-compatible API على loopback فقط.
- `main.py` يستخدم الموصل المحلي عندما يُضبط `AGENTZ_LOCAL_MODEL_ENDPOINT`، وإلا يبقى `BilingualCodeModel` المحلي الآمن هو الافتراضي.

## التشغيل على جهاز تطوير

نزّل الملف خارج GitHub:

```bash
python3 tools/download_model.py --destination models
```

شغّل LM Studio أو `llama.cpp` على الجهاز الذي يشغل الوكيل، ثم اضبط:

```bash
export AGENTZ_LOCAL_MODEL_ENDPOINT=http://127.0.0.1:1234/v1/chat/completions
export AGENTZ_LOCAL_MODEL=qwen2.5-coder-1.5b-instruct
```

في LM Studio يمكن تشغيل الخادم من Developer tab أو بواسطة `lms server start`. واجهة tool use تستخدم `/v1/chat/completions` وحقول الأدوات المتوافقة مع OpenAI.[2] لا يفتح AGENT Z الشبكة الخارجية تلقائيًا؛ العنوان المقبول للموصل المحلي هو loopback.

## حالة التحقق

تم اختبار manifest والموصل محليًا واختبار قبول المسار، مع **237 اختبارًا ناجحًا**. لم يتم تشغيل توليد حقيقي من النموذج في هذه البيئة، لأن `llama-cli` أو خادم LM Studio غير موجودين هنا. لم يُثبت التشغيل على SM-G610F، ولم يُرفع ملف GGUF إلى GitHub بسبب حجمه.

## روابط المصدر

[1]: https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF "Qwen2.5-Coder-1.5B-Instruct-GGUF model card"
[2]: https://lmstudio.ai/docs/developer/openai-compat/tools "LM Studio Tool Use documentation"
[3]: https://www.gsmarena.com/samsung_galaxy_j7_prime_2-9135.php "Samsung Galaxy J7 Prime 2 specifications"
