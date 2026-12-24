"""Authenticated local JSON storage for AGENT Z.

The key is supplied by the caller so platform-specific key custody can be
added later (Android Keystore). This module never stores the key beside the
encrypted payload unless the caller explicitly chooses that provider.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

try:  # not packaged on 32-bit Android; the platform cipher is used there
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None


class SecureStorageError(RuntimeError):
    """Raised when encrypted storage cannot be read or written safely."""


_FORMAT = "agentz-aesgcm-v1"
_NONCE_SIZE = 12
_KEY_SIZE = 32


def load_or_create_file_key(path: str | Path) -> bytes:
    """Load a key through Android Keystore or use the private-file fallback off-device."""

    try:
        from .android_keystore import AndroidKeystoreError, load_or_create_wrapped_key

        return load_or_create_wrapped_key(path, "agentz.storage.key")
    except (ImportError, AndroidKeystoreError) as error:
        if isinstance(error, AndroidKeystoreError) and "pyjnius is unavailable" not in str(error):
            raise SecureStorageError(f"Android Keystore could not protect key: {path}") from error
        pass
    except Exception as error:
        raise SecureStorageError(f"Android Keystore could not protect key: {path}") from error

    key_path = Path(path)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if key_path.exists():
            key = key_path.read_bytes()
            os.chmod(key_path, 0o600)
            _validate_key(key)
            return key
        key = os.urandom(_KEY_SIZE)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        descriptor = os.open(key_path, flags, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(key)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            if descriptor != -1:
                os.close(descriptor)
        return key
    except (OSError, ValueError) as error:
        raise SecureStorageError(f"could not load or create key: {key_path}") from error


class EncryptedJSONStore:
    """Atomically persist JSON authenticated and encrypted with AES-GCM."""

    def __init__(self, path: str | Path, key: bytes, *, associated_data: bytes = b"agentz"):
        self.path = Path(path)
        self.key = _validate_key(key)
        self.associated_data = associated_data

    def save(self, payload: Any) -> None:
        try:
            plaintext = json.dumps(
                payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            nonce = os.urandom(_NONCE_SIZE)
            ciphertext = _aes_gcm(True, self.key, nonce, plaintext, self.associated_data)
            envelope = {
                "format": _FORMAT,
                "nonce": _encode(nonce),
                "ciphertext": _encode(ciphertext),
            }
            serialized = json.dumps(
                envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path: Path | None = None
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                os.chmod(temporary_path, 0o600)
                temporary.write(serialized)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self.path)
            os.chmod(self.path, 0o600)
        except (OSError, TypeError, ValueError) as error:
            if "temporary_path" in locals() and temporary_path is not None:
                try:
                    temporary_path.unlink()
                except OSError:
                    pass
            raise SecureStorageError(f"could not save encrypted store: {self.path}") from error

    def load(self) -> Any:
        try:
            envelope = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(envelope, dict) or set(envelope) != {
                "format",
                "nonce",
                "ciphertext",
            }:
                raise ValueError("encrypted storage envelope mismatch")
            if envelope["format"] != _FORMAT:
                raise ValueError("unsupported encrypted storage format")
            nonce = _decode(envelope["nonce"])
            ciphertext = _decode(envelope["ciphertext"])
            if len(nonce) != _NONCE_SIZE:
                raise ValueError("invalid AES-GCM nonce")
            plaintext = _aes_gcm(False, self.key, nonce, ciphertext, self.associated_data)
            return json.loads(plaintext.decode("utf-8"))
        except (
            OSError,
            UnicodeError,
            TypeError,
            ValueError,
            json.JSONDecodeError,
        ) as error:
            if isinstance(error, SecureStorageError):
                raise
            raise SecureStorageError(f"could not load encrypted store: {self.path}") from error


def _aes_gcm(encrypt: bool, key: bytes, nonce: bytes, data: bytes, aad: bytes) -> bytes:
    """AES-256-GCM through `cryptography` on desktop or javax.crypto on Android."""

    try:
        if AESGCM is not None:
            cipher = AESGCM(key)
            operation = cipher.encrypt if encrypt else cipher.decrypt
            return operation(nonce, data, aad)
        from jnius import autoclass

        Cipher = autoclass("javax.crypto.Cipher")
        SecretKeySpec = autoclass("javax.crypto.spec.SecretKeySpec")
        GCMParameterSpec = autoclass("javax.crypto.spec.GCMParameterSpec")
        java_cipher = Cipher.getInstance("AES/GCM/NoPadding")
        java_cipher.init(
            Cipher.ENCRYPT_MODE if encrypt else Cipher.DECRYPT_MODE,
            SecretKeySpec(key, "AES"),
            GCMParameterSpec(128, nonce),
        )
        java_cipher.updateAAD(aad)
        # pyjnius returns Java bytes as signed integers.
        return bytes(value & 0xFF for value in java_cipher.doFinal(data))
    except Exception as error:
        raise ValueError("AES-GCM operation failed") from error


def _validate_key(key: bytes) -> bytes:
    if not isinstance(key, bytes) or len(key) != _KEY_SIZE:
        raise ValueError("AES-GCM storage key must be exactly 32 bytes")
    return key


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii")


def _decode(value: Any) -> bytes:
    if not isinstance(value, str) or not value:
        raise ValueError("encrypted field must be a non-empty string")
    return base64.urlsafe_b64decode(value.encode("ascii"))


__all__ = ["EncryptedJSONStore", "SecureStorageError", "load_or_create_file_key"]
