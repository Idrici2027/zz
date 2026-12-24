"""AGENT Z Android UI with local tasks, resume, approval, and safe startup."""

from __future__ import annotations

from pathlib import Path
import os
import re
from threading import Thread
from traceback import format_exc
from uuid import uuid4

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.logger import Logger
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from agentz import (
    AgentController,
    AgentState,
    AuditLog,
    BilingualCodeModel,
    CheckpointStore,
    CheckpointStoreError,
    DecisionEngine,
    ExecutionCheckpointStore,
    ExecutionEngine,
    AccessController,
    Guardrails,
    KnowledgeBase,
    LocalOpenAICompatibleModel,
    Principal,
    Role,
    PersistentMemory,
    RequestExecutor,
    TraceStore,
    ingest_file,
)
from agentz.arabic_text import display_line, display_text
from agentz.executor import default_registry_and_executor
from agentz.secure_storage import load_or_create_file_key
from agentz.server_client import IdriciServer, ServerError


APP_TITLE = "AGENT Z"
FONT = str(Path(__file__).resolve().parent / "assets" / "DejaVuSans.ttf")
HELP_TEXT = "اسأل أي سؤال، أو استعمل أوامر الملفات:\nاكتب ملف notes.txt: شراء الخبز\nاقرأ notes.txt\nاعرض الملفات"
STATUS_TEXT = "متصل بخادم إدريسي — وأوامر الملفات تنفذ على الهاتف"
# Only explicit file commands stay on the phone; everything else goes to the server.
LOCAL_COMMAND = re.compile(
    r"^\s*(?:(?:اكتب|أنشئ) ملف |(?:اقرأ|اقرا|افتح) (?:ملف )?[\w./-]+\.(?:py|js|ts|java|kt|txt)\s*$"
    r"|(?:اعرض الملفات|قائمة الملفات)\s*$)"
)


class ZApp(App):
    """Chat UI connected to the durable local agent lifecycle."""

    title = APP_TITLE

    def build(self):
        Window.clearcolor = (0.018, 0.018, 0.022, 1)
        Window.softinput_mode = "below_target"
        self.history = []
        self.last_observation = None
        self.server = IdriciServer()
        self.generation = 0
        self.pending_task_id = None
        self.pending_text = ""
        self.pending_prompt = None
        self.approval_decision = None
        self.startup_error = None
        self.guardrails = Guardrails()
        self.access = AccessController(Principal("android-user", Role.USER))

        try:
            self.model = (
                LocalOpenAICompatibleModel()
                if os.environ.get("AGENTZ_LOCAL_MODEL_ENDPOINT")
                else BilingualCodeModel()
            )
            self.controller, self.registry = self._create_controller()
        except Exception as error:  # startup must render a diagnostic instead of exiting
            self.controller = None
            self.registry = None
            self.startup_error = error
            self._write_startup_error(error)

        root = BoxLayout(orientation="vertical", padding=(dp(10), dp(8)), spacing=dp(7))
        root.add_widget(self._header())
        root.add_widget(self._dashboard())
        self.transcript = GridLayout(cols=1, spacing=8, size_hint_y=None, padding=8)
        self.transcript.bind(minimum_height=self.transcript.setter("height"))
        self.scroll = ScrollView()
        self.scroll.add_widget(self.transcript)
        root.add_widget(self.scroll)

        self.status = Label(
            text=display_line("خطأ بدء التشغيل" if self.startup_error else "جاهز"),
            font_name=FONT,
            size_hint_y=None,
            height=dp(30),
            color=(0.88, 0.88, 0.9, 1),
            halign="right",
            valign="middle",
        )
        self.status.bind(size=self.status.setter("text_size"))
        root.add_widget(self.status)

        # TextInput cannot join Arabic letters, so a preview above it shows them joined.
        self.preview = Label(
            text=display_line("اكتب طلبك هنا"),
            font_name=FONT,
            color=(0.62, 0.62, 0.66, 1),
            size_hint_y=None,
            height=dp(44),
            halign="right",
            valign="middle",
            shorten=True,
        )
        self.preview.bind(size=self.preview.setter("text_size"))
        root.add_widget(self.preview)
        self.input = TextInput(
            font_name=FONT,
            font_size=sp(16),
            multiline=True,
            keyboard_suggestions=False,
            size_hint_y=None,
            height=dp(76),
            background_normal="",
            background_active="",
            background_color=(0.055, 0.055, 0.065, 1),
            foreground_color=(0.95, 0.95, 0.96, 1),
            cursor_color=(0.95, 0.12, 0.16, 1),
        )
        self.input.bind(text=self._update_preview)
        root.add_widget(self.input)

        actions = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(5))
        self.send_button = send = self._styled_button("إرسال", accent=True)
        send.bind(on_press=self._submit)
        self.resume_button = self._styled_button("استئناف")
        self.resume_button.bind(on_press=self._resume_latest)
        self.approve_button = self._styled_button("موافقة")
        self.approve_button.bind(on_press=self._approve_pending)
        self.reject_button = self._styled_button("رفض")
        self.reject_button.bind(on_press=self._reject_pending)
        clear = self._styled_button("مسح", size_hint_x=0.7)
        clear.bind(on_press=self._clear_chat)
        for button in (send, self.resume_button, self.approve_button, self.reject_button, clear):
            actions.add_widget(button)
        root.add_widget(actions)

        if self.startup_error:
            self._append_message(
                "error",
                "تعذر بدء الوكيل بأمان. اضغط استئناف بعد إصلاح البيانات أو أرسل سجل startup.log للدعم.\n"
                + str(self.startup_error),
            )
            self._set_buttons(False)
        else:
            self._append_message("system", f"{STATUS_TEXT}\n{HELP_TEXT}")
            self._refresh_task_controls()
        return root

    def _styled_button(self, text: str, *, accent: bool = False, size_hint_x=1):
        button = Button(
            text=display_line(text),
            font_name=FONT,
            font_size=sp(14),
            color=(1, 1, 1, 1),
            size_hint_x=size_hint_x,
            background_normal="",
            background_down="",
            background_color=(0.42, 0.025, 0.04, 1) if accent else (0.075, 0.075, 0.085, 1),
        )
        return button

    def _header(self):
        header = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(8), padding=(dp(5), 0))
        title = Label(
            text="AGENT Z",
            font_name=FONT,
            font_size=sp(25),
            bold=True,
            color=(0.94, 0.93, 0.91, 1),
            size_hint_x=0.62,
            halign="left",
            valign="middle",
        )
        title.bind(size=title.setter("text_size"))
        mark = Label(
            text="Z  /  INTELLIGENT AGENT",
            font_name=FONT,
            font_size=sp(10),
            color=(0.86, 0.12, 0.16, 1),
            halign="right",
            valign="middle",
        )
        mark.bind(size=mark.setter("text_size"))
        header.add_widget(title)
        header.add_widget(mark)
        return header

    def _dashboard(self):
        panel = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(178), spacing=dp(7))
        hero = Label(
            text=display_line("‏من الظل… إلى التنفيذ\nالعقل المحلي • خادم إدريسي • أدوات الهاتف"),
            font_name=FONT,
            font_size=sp(13),
            color=(0.72, 0.72, 0.75, 1),
            size_hint_y=None,
            height=dp(45),
            halign="center",
            valign="middle",
        )
        hero.bind(size=hero.setter("text_size"))
        panel.add_widget(hero)
        row1 = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(7))
        row2 = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(7))
        items = [
            ("محادثة ذكية", self._focus_chat),
            ("ملفات مساحة العمل", self._list_workspace),
            ("إنشاء ملف", self._prepare_file),
            ("بحث وسؤال", self._prepare_research),
            ("استئناف مهمة", self._resume_latest),
            ("الذاكرة والحالة", self._show_agent_status),
        ]
        for index, (label, callback) in enumerate(items):
            button = self._styled_button(label, accent=(index == 0))
            button.bind(on_press=callback)
            (row1 if index < 3 else row2).add_widget(button)
        panel.add_widget(row1)
        panel.add_widget(row2)
        return panel

    def _focus_chat(self, _button):
        self.input.focus = True
        self._set_status("اكتب ما تريد من الوكيل", "ready")

    def _quick_local(self, command: str):
        self.input.text = command
        self.input.focus = True
        self._submit(None)

    def _list_workspace(self, _button):
        self._quick_local("اعرض الملفات")

    def _prepare_file(self, _button):
        self.input.text = "اكتب ملف notes.txt: اكتب محتوى الملف هنا"
        self.input.focus = True
        self.input.select_all()
        self._set_status("عدّل اسم الملف ومحتواه ثم اضغط إرسال", "ready")

    def _prepare_research(self, _button):
        self.input.text = "ابحث واشرح لي: "
        self.input.focus = True
        self._set_status("سيُرسل السؤال إلى خادم إدريسي عند الإرسال", "ready")

    def _show_agent_status(self, _button):
        if not self.controller:
            self._append_message("error", "الوكيل المحلي غير جاهز؛ راجع startup.log")
            return
        tasks = self.controller.state.tasks()
        memories = self.controller.memory.list()
        waiting = sum(task.state is AgentState.WAITING_APPROVAL for task in tasks)
        summary = (
            "حالة AGENT Z\n"
            f"المهام المحفوظة: {len(tasks)}\n"
            f"عناصر الذاكرة: {len(memories)}\n"
            f"مهام تنتظر الموافقة: {waiting}\n"
            f"مساحة العمل: {self.app_dir / 'workspace'}\n"
            f"خادم المحادثة: {self.server.url}"
        )
        self._append_message("system", summary)
        self._set_status("تم عرض حالة الوكيل", "succeeded")

    def _create_controller(self):
        app_dir = Path(self.user_data_dir)
        app_dir.mkdir(parents=True, exist_ok=True)
        self.app_dir = app_dir
        storage_key = load_or_create_file_key(app_dir / "storage.key")
        self.state_store = CheckpointStore(app_dir / "state.json", encryption_key=storage_key)
        self.execution_store = ExecutionCheckpointStore(
            app_dir / "execution.json", encryption_key=storage_key
        )
        state = None
        try:
            state = self.state_store.load()
        except CheckpointStoreError:
            # Preserve a corrupt file for diagnosis; never make startup fatal.
            corrupt = app_dir / "state.corrupt.json"
            try:
                (app_dir / "state.json").replace(corrupt)
            except OSError:
                pass
            Logger.warning("Z: state checkpoint was corrupt; starting with a fresh state")

        registry, tool_executor = default_registry_and_executor(app_dir / "workspace")
        execute = tool_executor.execute

        def record_observation(call, **options):
            observation = execute(call, **options)
            if self.last_observation is None:  # later steps only verify the first one
                self.last_observation = observation
            return observation

        tool_executor.execute = record_observation
        if hasattr(self.model, "bind_tool_registry"):
            self.model.bind_tool_registry(registry)
        knowledge = KnowledgeBase()
        knowledge_dir = app_dir / "knowledge"
        knowledge_dir.mkdir(parents=True, exist_ok=True)
        for document in sorted(knowledge_dir.iterdir()):
            if document.is_file() and document.suffix.casefold() in {".txt", ".md", ".pdf"}:
                try:
                    ingest_file(knowledge, document, access_tags=("public",))
                except ValueError as error:
                    Logger.warning("Z: could not ingest %s: %s", document.name, error)
        request_executor = RequestExecutor(
            decision=DecisionEngine(),
            execution=ExecutionEngine(),
            registry=registry,
            tool_executor=tool_executor,
            checkpoint_store=self.execution_store,
            audit_log=AuditLog(app_dir / "audit.jsonl"),
        )
        controller = AgentController(
            request_executor=request_executor,
            state=state,
            checkpoint_store=self.state_store,
            memory=PersistentMemory(app_dir / "memory.json", encryption_key=storage_key),
            local_model=self.model,
            guardrails=self.guardrails,
            access=self.access,
            knowledge=knowledge,
            trace_store=TraceStore(app_dir / "traces.jsonl"),
        )
        return controller, registry

    def _submit(self, _button) -> None:
        text = self.input.text.strip()
        if not text:
            self._set_status("يرجى كتابة طلب", "warning")
            return
        if self.controller is None:
            self._set_status("التطبيق غير جاهز — راجع startup.log", "failed")
            return
        input_check = self.guardrails.inspect_input(text)
        if not input_check.allowed:
            self._set_status("تم حجب الطلب لأسباب أمنية", "failed")
            self._append_message("error", ", ".join(input_check.reasons))
            return
        self._append_message("user", text)
        self.input.text = ""
        if not LOCAL_COMMAND.match(text):
            self._ask_server(text)
            return
        self.pending_task_id = f"android-{uuid4().hex[:12]}"
        self.pending_text = text
        self.approval_decision = None
        self.pending_prompt = self.model.analyze(text)
        self._run_pending(resume=False)

    def _ask_server(self, text: str) -> None:
        self.send_button.disabled = True
        self._set_status("أنتظر رد الخادم، قد يستغرق دقيقة", "executing")
        server, generation = self.server, self.generation

        def work() -> None:
            try:
                answer, state = server.send(text), "succeeded"
            except ServerError as error:
                answer, state = str(error), "failed"
            Clock.schedule_once(lambda _dt: self._show_reply(generation, answer, state))

        Thread(target=work, daemon=True).start()

    def _show_reply(self, generation: int, answer: str, state: str) -> None:
        self.send_button.disabled = False
        if generation != self.generation:  # the chat was cleared meanwhile
            return
        self._set_status("تم" if state == "succeeded" else "لم ينجح", state)
        role = "agent" if state == "succeeded" else "error"
        self._append_message(role, self.controller.sanitize_output(answer))

    def _run_pending(self, *, resume: bool) -> None:
        if not self.pending_task_id:
            return
        self.last_observation = None
        self._set_status(
            "استئناف التخطيط والتنفيذ" if resume else "تحليل وتنفيذ المهمة", "executing"
        )
        try:
            report = self.controller.run_autonomous(
                self.pending_text,
                task_id=self.pending_task_id,
                approval=self._approval_gate,
                resume=resume,
            )
            self._render_report(report, self.pending_prompt)
            if report.task.state is AgentState.WAITING_APPROVAL:
                self._set_status("تنتظر موافقتك قبل الأثر الحساس", "warning")
            self._refresh_task_controls()
        except (OSError, PermissionError, ValueError, RuntimeError) as error:
            self._set_status("فشل آمن — لم يعد التطبيق يخرج", "failed")
            self._append_message("error", str(error))
            self._refresh_task_controls()

    def _approval_gate(self, _step) -> bool:
        return self.approval_decision is True

    def _approve_pending(self, _button) -> None:
        if not self.pending_task_id:
            return
        self.approval_decision = True
        self._append_message("system", "تم تسجيل الموافقة؛ سيُستأنف التنفيذ الآن.")
        self._run_pending(resume=True)
        self.approval_decision = None

    def _reject_pending(self, _button) -> None:
        if not self.pending_task_id or self.controller is None:
            return
        try:
            task = self.controller.reject_approval(self.pending_task_id)
            self._append_message("system", f"تم رفض المهمة {task.task_id} ولم تُستدعَ الأداة.")
            self._set_status("تم الرفض بأمان", "failed")
        except (KeyError, ValueError, RuntimeError) as error:
            self._append_message("error", str(error))
        self._refresh_task_controls()

    def _resume_latest(self, _button) -> None:
        if self.controller is None:
            return
        candidates = [
            task
            for task in self.controller.state.tasks()
            if task.state
            in {AgentState.WAITING_APPROVAL, AgentState.EXECUTING, AgentState.PLANNING}
        ]
        if not candidates:
            self._set_status("لا توجد مهمة قابلة للاستئناف", "warning")
            return
        task = candidates[-1]
        self.pending_task_id = task.task_id
        self.pending_text = task.goal
        self.approval_decision = None
        self.pending_prompt = self.model.analyze(task.goal)
        self._run_pending(resume=True)

    def _refresh_task_controls(self) -> None:
        waiting = bool(
            self.controller
            and self.pending_task_id
            and self.controller.state.get_task(self.pending_task_id).state
            is AgentState.WAITING_APPROVAL
        )
        self.approve_button.disabled = not waiting
        self.reject_button.disabled = not waiting
        self.resume_button.disabled = self.controller is None

    def _set_buttons(self, enabled: bool) -> None:
        for button in (self.resume_button, self.approve_button, self.reject_button):
            button.disabled = not enabled

    def _render_report(self, report, prompt) -> None:
        status = report.request.status
        labels = {
            "succeeded": "تم",
            "failed": "لم ينجح",
            "waiting_approval": "تنتظر موافقتك",
            "needs_clarification": "لم أفهم الطلب",
        }
        self._set_status(labels.get(status, status), status)
        execution = report.request.execution
        if execution is None:
            self._append_message("agent", f"لم أفهم الطلب.\n{HELP_TEXT}")
            return
        observation = self.last_observation
        if status != "succeeded" or observation is None:
            details = "\n".join(step.summary for step in execution.steps)
            self._append_message(
                "agent", self.controller.sanitize_output(f"{labels.get(status, status)}\n{details}")
            )
            return
        data = observation.data if isinstance(observation.data, dict) else {}
        if "content" in data:
            answer = f"محتوى {data['path']}:\n{data['content'][:3000]}"
        elif "files" in data:
            answer = "الملفات:\n" + ("\n".join(data["files"]) or "لا توجد ملفات")
        else:
            answer = observation.summary
        self._append_message("agent", self.controller.sanitize_output(answer))

    def _update_preview(self, _widget, text: str) -> None:
        last_line = text.split("\n")[-1]
        self.preview.text = display_line(last_line[-40:])

    def _append_message(self, role: str, text: str) -> None:
        self.history.append((role, text))
        names = {"user": "أنت", "agent": "الوكيل", "system": "النظام", "error": "خطأ"}
        message = Label(
            font_name=FONT,
            font_size=sp(15),
            color=(0.9, 0.9, 0.92, 1) if role in {"agent", "system"} else (1, 0.72, 0.72, 1),
            size_hint_y=None,
            halign="right",
            valign="top",
            padding=(dp(8), dp(6)),
        )
        logical = f"{names.get(role, role)}:\n{text}"
        measure = CoreLabel(font_name=FONT, font_size=sp(15))

        def layout(instance, width) -> None:
            limit = max(width - dp(24), dp(100))
            instance.text = display_text(
                logical, lambda line: measure.get_extents(line)[0] <= limit
            )
            instance.text_size = (width, None)

        message.bind(width=layout)
        message.bind(texture_size=lambda instance, size: setattr(instance, "height", size[1]))
        layout(message, Window.width - dp(20))
        self.transcript.add_widget(message)
        self.scroll.scroll_y = 0

    def _set_status(self, text: str, state: str) -> None:
        self.status.text = display_line(text)
        self.status.color = {
            "succeeded": (0.25, 0.8, 0.45, 1),
            "failed": (1, 0.2, 0.22, 1),
            "warning": (1, 0.62, 0.18, 1),
            "planning": (0.45, 0.65, 1, 1),
            "executing": (0.9, 0.25, 0.3, 1),
        }.get(state, (0.12, 0.12, 0.16, 1))

    def _clear_chat(self, _button) -> None:
        self.transcript.clear_widgets()
        self.history.clear()
        self.generation += 1
        self.server = IdriciServer()
        self._set_status("جاهز", "ready")
        self._append_message("system", STATUS_TEXT)

    def _write_startup_error(self, error: Exception) -> None:
        try:
            app_dir = Path(self.user_data_dir)
            app_dir.mkdir(parents=True, exist_ok=True)
            (app_dir / "startup.log").write_text(format_exc(), encoding="utf-8")
        except Exception:
            Logger.exception("Z: could not write startup.log")


if __name__ == "__main__":
    ZApp().run()
