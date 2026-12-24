import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agentz import (
    AgentController,
    BilingualCodeModel,
    DecisionEngine,
    ExecutionEngine,
    RequestExecutor,
    TraceStore,
    secure_storage,
)
from agentz.arabic_text import display_line, display_text
from agentz.executor import default_registry_and_executor


class _FakeCipher:
    ENCRYPT_MODE, DECRYPT_MODE = 1, 2

    @classmethod
    def getInstance(cls, _name):
        return cls()

    def init(self, mode, key, spec):
        self.mode, self.key, self.nonce = mode, key, spec

    def updateAAD(self, aad):
        self.aad = aad

    def doFinal(self, data):
        cipher = AESGCM(self.key)
        operation = cipher.encrypt if self.mode == 1 else cipher.decrypt
        result = operation(self.nonce, data, self.aad)
        return [item - 256 if item > 127 else item for item in result]  # signed like Java


class AndroidSupportTests(unittest.TestCase):
    def test_platform_cipher_is_compatible_with_desktop_storage(self):
        classes = {
            "javax.crypto.Cipher": _FakeCipher,
            "javax.crypto.spec.SecretKeySpec": lambda key, _name: key,
            "javax.crypto.spec.GCMParameterSpec": lambda _bits, nonce: nonce,
        }
        jnius = types.SimpleNamespace(autoclass=classes.__getitem__)
        with tempfile.TemporaryDirectory() as folder:
            store = secure_storage.EncryptedJSONStore(Path(folder) / "a.json", bytes(range(32)))
            with mock.patch.object(secure_storage, "AESGCM", None):
                with mock.patch.dict(sys.modules, {"jnius": jnius}):
                    store.save({"text": "مرحبا"})
                    self.assertEqual(store.load(), {"text": "مرحبا"})
            self.assertEqual(store.load(), {"text": "مرحبا"})

    def test_arabic_letters_are_joined_and_ordered(self):
        self.assertEqual(display_line("بب"), "\ufe90\ufe91")
        self.assertEqual(display_line("لا"), "\ufefb")
        self.assertTrue(display_line("ملف notes.txt").startswith("notes.txt "))
        self.assertEqual(display_line("hello"), "hello")

    def test_wrapping_keeps_the_first_words_on_the_first_line(self):
        lines = display_text("اول ثاني", lambda line: len(line) <= 5).split("\n")
        self.assertEqual(lines, [display_line("اول"), display_line("ثاني")])


class TracedRunTests(unittest.TestCase):
    def test_autonomous_run_with_trace_store_does_not_crash(self):
        with tempfile.TemporaryDirectory() as folder:
            registry, executor = default_registry_and_executor(Path(folder) / "workspace")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                ),
                local_model=BilingualCodeModel(),
                trace_store=TraceStore(Path(folder) / "traces.jsonl"),
            )
            report = controller.run_autonomous("اكتب ملف a.txt: نص", task_id="t1")
            self.assertEqual(report.request.status, "succeeded")
            self.assertEqual((Path(folder) / "workspace" / "a.txt").read_text("utf-8"), "نص")
