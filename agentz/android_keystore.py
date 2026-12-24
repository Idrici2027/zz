"""Android Keystore wrapping for the AGENT Z local data key."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

KEY_SIZE = 32


class AndroidKeystoreError(RuntimeError):
    """Raised when Android Keystore cannot protect the data key."""


def load_or_create_wrapped_key(path: str | Path, alias: str) -> bytes:
    """Load or create a data key wrapped by a non-exportable Keystore AES key."""

    try:
        from jnius import autoclass
    except ImportError as error:
        raise AndroidKeystoreError("pyjnius is unavailable") from error

    try:
        KeyStore = autoclass("java.security.KeyStore")
        Cipher = autoclass("javax.crypto.Cipher")
        KeyGenerator = autoclass("javax.crypto.KeyGenerator")
        KeyProperties = autoclass("android.security.keystore.KeyProperties")
        KeyGenParameterSpecBuilder = autoclass(
            "android.security.keystore.KeyGenParameterSpec$Builder"
        )
        GCMParameterSpec = autoclass("javax.crypto.spec.GCMParameterSpec")

        keystore = KeyStore.getInstance("AndroidKeyStore")
        keystore.load(None)
        if not keystore.containsAlias(alias):
            builder = KeyGenParameterSpecBuilder(
                alias,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT,
            )
            builder.setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            builder.setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
            generator.init(builder.build())  # returns void, so it cannot be chained
            generator.generateKey()
        secret_key = keystore.getKey(alias, None)

        key_path = Path(path)
        key_path.parent.mkdir(parents=True, exist_ok=True)
        if key_path.exists():
            raw = key_path.read_bytes()
            if len(raw) == KEY_SIZE:
                data_key = raw
                _save_wrapped(key_path, _wrap(Cipher, secret_key, data_key))
                return data_key
            envelope = json.loads(raw.decode("utf-8"))
            return _unwrap(Cipher, GCMParameterSpec, secret_key, envelope)

        data_key = os.urandom(KEY_SIZE)
        _save_wrapped(key_path, _wrap(Cipher, secret_key, data_key))
        return data_key
    except Exception as error:
        if isinstance(error, AndroidKeystoreError):
            raise
        raise AndroidKeystoreError("Android Keystore key operation failed") from error


def _wrap(cipher_class: Any, secret_key: Any, data_key: bytes) -> dict[str, str]:
    cipher = cipher_class.getInstance("AES/GCM/NoPadding")
    cipher.init(cipher_class.ENCRYPT_MODE, secret_key)
    return {
        "format": "agentz-keystore-wrap-v1",
        "iv": encode(_as_bytes(cipher.getIV())),
        "ciphertext": encode(_as_bytes(cipher.doFinal(data_key))),
    }


def _unwrap(cipher_class: Any, gcm_spec_class: Any, secret_key: Any, envelope: Any) -> bytes:
    if not isinstance(envelope, dict) or set(envelope) != {"format", "iv", "ciphertext"}:
        raise AndroidKeystoreError("wrapped key envelope mismatch")
    if envelope["format"] != "agentz-keystore-wrap-v1":
        raise AndroidKeystoreError("unsupported wrapped key format")
    iv = decode(envelope["iv"])
    ciphertext = decode(envelope["ciphertext"])
    cipher = cipher_class.getInstance("AES/GCM/NoPadding")
    cipher.init(cipher_class.DECRYPT_MODE, secret_key, gcm_spec_class(128, iv))
    data_key = _as_bytes(cipher.doFinal(ciphertext))
    if len(data_key) != KEY_SIZE:
        raise AndroidKeystoreError("unwrapped data key has invalid length")
    return data_key


def _save_wrapped(path: Path, envelope: dict[str, str]) -> None:
    path.write_text(json.dumps(envelope, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    os.chmod(path, 0o600)


def _as_bytes(value: Any) -> bytes:
    return bytes(item & 0xFF for item in value)  # Java bytes are signed


def encode(value: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(value).decode("ascii")


def decode(value: Any) -> bytes:
    import base64

    if not isinstance(value, str) or not value:
        raise AndroidKeystoreError("wrapped key field must be a non-empty string")
    return base64.urlsafe_b64decode(value.encode("ascii"))
