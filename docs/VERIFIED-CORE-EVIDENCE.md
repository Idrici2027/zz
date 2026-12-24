# AGENT Z — أدلة النواة القابلة للتحقق

هذا السجل يربط نقاط خارطة 100 باختبارات قبول قابلة لإعادة التشغيل. لا يثبت APK أو SM-G610F؛ تلك النقاط تبقى غير متحققة حتى يتوفر تشغيل Android فعلي.

## بوابة التشغيل المحلي

- الأمر: `python -m unittest discover -s tests -q`
- آخر نتيجة محلية: **218 اختباراً ناجحاً**؛ `Ruff check` و`Ruff format --check` و`compileall` وsecret scan و`git diff --check` ناجحة. هذه نتيجة محلية فقط؛ لم يُشغّل CI لدفعة الشبكة بعد.
- GitHub Actions `Python tests` ناجح على Python 3.11 و3.12 لخط الأساس `d754d66dc7108ac0e9a33d1ca4054514f31c557f`: [التشغيل 51049534222](https://github.com/Idrici2027/z/actions/runs/51049534222).
- فحوص CI: Ruff lint، Ruff format، compileall، secret scan، وPython 3.11/3.12.
- المسار المرجعي: `AgentController → RequestExecutor → ToolRegistry → ExecutionEngine → ResultVerifier → checkpoint/memory`.

## النقاط التي اجتازت معيار القبول المحلي

| النقاط | الدليل الأساسي |
|---:|---|
| 46 | `tests/test_goal_understanding.py` — فهم عربي/إنجليزي وحالات الغموض |
| 47 | `tests/test_decomposition.py` و`tests/test_planning.py` — خطة DAG واعتماديات وخطوة تحقق |
| 48 | `tests/test_resource_estimation.py` — قبول/تأجيل حسب الميزانية |
| 49 | `tests/test_execution.py` — تنفيذ bounded وإلغاء وموافقة ودليل |
| 50 | `tests/test_replanning.py` — تصنيف فشل ومحاولات محدودة وfallback |
| 51 | `tests/test_state_engine.py` و`tests/test_agent_controller.py` — lifecycle وcheckpoint |
| 52 | `tests/test_task_manager.py` — priority/FIFO/bounded slots وfailure recovery؛ استعادة مهمة من checkpoint وتشغيلها ذاتياً قبل متابعة الطابور |
| 53 | `tests/test_mobile_bindings.py` — ربط الخطة بأدوات مسجلة فقط |
| 54 | `tests/test_single_agent_e2e.py` — تقرير موحد ونجاح بعد تحقق الدليل |
| 56 | `tests/test_tools.py` — ToolRegistry/schema/version |
| 57 | `tests/test_tools.py` و`tests/test_agent_controller.py` — approval للأثر الخارجي |
| 59 | `tests/test_audit.py` — سجل منقح مرتبط بالطلب والأداة |
| 60 | `tests/test_executor.py` و`tests/test_mobile_bindings.py` — أدوات مساحة عمل محدودة |
| 76 | `tests/test_verification.py` و`tests/test_single_agent_e2e.py` — عقود تحقق وأدلة |
| 77 | `tests/test_orchestration.py` — retry آمن وidempotency وresume دون تكرار |

## حدود هذه الحالة

هذه النقاط مثبتة على Python محلياً وCI فقط. لا تُعد دليلاً على بناء APK أو التشغيل على API 27 أو SM-G610F أو kill/restart فعلي للتطبيق. النقاط 68 و70 و78 و98 وغيرها التي تتطلب Android تبقى غير `VERIFIED`.

## تقدم لا يدخل في العدد الرسمي

اختبارات سياسة الشبكة تثبت أن `read_url` وMCP يرفضان التنفيذ المباشر افتراضياً، وأن إنشاء `MCPClient` لا يحل DNS، وأن عملياته تحتاج `allow_network=True` قبل DNS/HTTP. ويظل تفعيل الشبكة منفصلاً عن موافقة MCP على الأثر الخارجي. `AgentRuntime` يرفض النموذج غير المحلي افتراضياً، ويقبل تشغيله فقط مع تفعيل صريح؛ `AgentController` يرفضه حتى عند تفعيل الأدوات الشبكية. هذه عقود Python وليست اعتراضاً شاملاً لـegress. الاختبارات تستخدم adapters وهمية ولا تتصل بالإنترنت. تبقى milestone 55 `IN PROGRESS` حتى إثبات اعتراض egress وتتبّع endpoint AI في كل حالات الوكيل؛ لذلك لا تضاف إلى عدد النقاط الـ15 المتحققة.
