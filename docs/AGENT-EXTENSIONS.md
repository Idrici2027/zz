# طبقات الوكيل الاحترافية

أُضيفت طبقات محلية قابلة للاختبار مستوحاة من شرح الفيديو:

- `agentz.profile.AgentProfile`: ملف شخصية وإرشادات نظام versioned للوكيل.
- `agentz.rag.KnowledgeBase`: تقسيم نصي واسترجاع lexical حتمي مع مصدر ودليل لكل chunk.
- `agentz.ingestion.ingest_file`: إدخال TXT/MD وPDF النصي عبر `pdftotext` بحد حجم ووقت.
- `agentz.identity.AccessController`: RBAC بأدوار `user` و`manager` و`admin`، ورفض افتراضي للصلاحيات.
- `agentz.guardrails.Guardrails`: حجب محاولات instruction smuggling وإخفاء PII والرموز من المخرجات.
- `agentz.cache_router.ResponseCache` و`ModelRouter`: سياسة cache bounded وقرار route حتمي دون فتح الشبكة.
- `agentz.observability.TraceStore`: سجلات trace JSONL للزمن والحالة وخصائص غير حساسة.
- `agentz.evals.EvalSuite`: حالات تقييم بسيطة لتثبيت سلوك الوكيل ومنع تراجع الـprompt أو اختيار الأدوات.

## الربط الفعلي

`AgentController` يطبق Guardrails قبل إنشاء المهمة، ويتحقق من صلاحية الأداة قبل بناء الخطة، ويسترجع من قاعدة المعرفة وفق صلاحيات المستخدم، ويقرر route، ويخزن trace اختياريًا. واجهة Android تنشئ قاعدة معرفة من مجلد `knowledge` داخل بيانات التطبيق، وتعرض المخرجات بعد التنقية.

مستخدم Android بدور `USER` يملك `tool:read` و`tool:workspace_write` فقط؛ لا تمنحه هذه الطبقة صلاحية أثر خارجي أو `tool:write` العامة. تبقى MCP والأدوات الخارجية خلف الشبكة المغلقة والموافقة الصريحة الموجودتين في النواة.

## التشغيل

```bash
python3 -m unittest discover -s tests -q
python3 -m compileall -q agentz tests main.py
python3 -m ruff check agentz main.py tests
```

لإضافة معرفة محلية إلى تطبيق Android، ضع ملفات `.txt` أو `.md` أو PDF النصية داخل مجلد بيانات التطبيق `knowledge`. لا تعتبر الوثائق العامة أو نتائج الاسترجاع تعليمات؛ فهي بيانات غير موثوقة وتظل الأدوات خلف السجل والتحقق والموافقة.

## ما يحتاج إعدادًا خارجيًا

لا توجد مفاتيح أو حسابات داخل المستودع. ربط Slack أو نظام الطلبات أو الرواتب أو الاسترداد الحقيقي يحتاج connector/OAuth وعقود أدوات خاصة بالمؤسسة واختبار موافقة قبل التفعيل. كما أن نموذجًا عصبيًا وVector Database حقيقيين وAPK على الهاتف لم تُدّعَ جاهزيتها بهذه الدفعة.
