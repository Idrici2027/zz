"""Chat client for the Idrici backend on Render (same contract as the Flutter app).

POST /chat with the X-API-Key header; the answer is in the "reply" field.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import ssl
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_URL = "https://idrici-ai-agent.onrender.com/chat"
MAX_HISTORY = 20
TIMEOUT_SECONDS = 90  # a sleeping Render service can take a while to wake
_KEY_FILE = Path(__file__).resolve().parent.parent / "server_key.txt"


class ServerError(RuntimeError):
    """Raised with a message that can be shown to the user."""


def _api_key() -> str:
    key = os.environ.get("IDRICI_API_KEY", "")
    if not key and _KEY_FILE.is_file():  # written by the build workflow from a secret
        key = _KEY_FILE.read_text(encoding="utf-8")
    return key.strip()


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # Android has no certificate file that Python can find
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


class IdriciServer:
    def __init__(self, url: str | None = None, api_key: str | None = None, opener=urlopen):
        self.url = url or os.environ.get("IDRICI_URL", DEFAULT_URL)
        self.api_key = _api_key() if api_key is None else api_key
        self._open = opener
        self.history: list[dict[str, str]] = []

    def send(self, message: str) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        body = {"message": message, "input_mode": "text", "history": self.history[-MAX_HISTORY:]}
        request = Request(self.url, json.dumps(body).encode("utf-8"), headers, method="POST")
        options = {"timeout": TIMEOUT_SECONDS}
        if self.url.startswith("https:"):
            options["context"] = _ssl_context()
        try:
            with self._open(request, **options) as response:
                data = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code == 401:
                raise ServerError("الخادم رفض المفتاح (401). تأكد من IDRICI_API_KEY.") from error
            raise ServerError(f"خطأ من الخادم: {error.code}") from error
        except (URLError, OSError) as error:
            raise ServerError(
                "تعذر الاتصال بالخادم. تأكد من الإنترنت ثم أعد المحاولة بعد دقيقة."
            ) from error
        except ValueError as error:
            raise ServerError("رد غير مفهوم من الخادم.") from error
        reply = data.get("reply") if isinstance(data, dict) else None
        if not isinstance(reply, str) or not reply:
            raise ServerError("لم يصل رد من الخادم.")
        self.history += [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
        del self.history[:-MAX_HISTORY]
        return reply


__all__ = ["DEFAULT_URL", "IdriciServer", "ServerError"]
