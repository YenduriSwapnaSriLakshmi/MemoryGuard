"""Authenticated AES-256-GCM encryption manager for MemoryGuard protected memories and documents."""

from __future__ import annotations

import base64
import hashlib
import logging
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.config import get_settings

logger = logging.getLogger("memoryguard.privacy.encryption")

_AESGCM_PREFIX = "aes256gcm:v1:"
_FILE_MAGIC = b"MGENC1:"


class EncryptionConfigurationError(RuntimeError):
    """Raised when the MemoryGuard encryption key is missing or invalid."""


class EncryptionDecryptionError(RuntimeError):
    """Raised when ciphertext authentication tag verification or decryption fails."""


class EncryptionManager:
    """Provides AES-256-GCM authenticated encryption for MemoryGuard protected data.

    Derives a 256-bit key from MEMORYGUARD_ENCRYPTION_KEY in memory (never stored with ciphertext).
    Retains read compatibility with legacy Fernet tokens stored before the AES-256-GCM upgrade.
    """

    ALGORITHM_NAME = "AES-256-GCM"
    KEY_VERSION = "v1"

    def __init__(self, key: str | None = None) -> None:
        raw_key = key if key is not None else get_settings().memoryguard_encryption_key
        self._key_str = (raw_key or "").strip()
        self._aes_key, self._legacy_fernet = self._derive_keys(self._key_str)
        self._aesgcm = AESGCM(self._aes_key)

    @staticmethod
    def _derive_keys(key_str: str) -> tuple[bytes, Fernet]:
        if not key_str or key_str.startswith("CHANGE_ME") or len(key_str) < 16:
            raise EncryptionConfigurationError(
                "MEMORYGUARD_ENCRYPTION_KEY is not configured. Generate a valid 32-byte key."
            )
        try:
            fernet = Fernet(key_str.encode("utf-8"))
            raw_bytes = base64.urlsafe_b64decode(key_str.encode("utf-8"))
            if len(raw_bytes) == 32:
                aes_key = hashlib.sha256(b"memoryguard-aes256gcm-v1:" + raw_bytes).digest()
                return aes_key, fernet
        except Exception:
            pass

        # Support high-entropy secret strings (e.g. cloud-generated 32+ char secrets) deterministically
        if len(key_str) >= 24:
            derived_raw = hashlib.sha256(b"memoryguard-fernet-compat-v1:" + key_str.encode("utf-8")).digest()
            compat_fernet = Fernet(base64.urlsafe_b64encode(derived_raw))
            aes_key = hashlib.sha256(b"memoryguard-aes256gcm-v1:" + derived_raw).digest()
            return aes_key, compat_fernet

        raise EncryptionConfigurationError(
            "Invalid MEMORYGUARD_ENCRYPTION_KEY format. Expected a 32-byte Fernet key or >=24 char secret."
        )

    @classmethod
    def validate_key(cls, key: str | None = None) -> bool:
        """Validate that the configured encryption key is well-formed."""
        target = key if key is not None else get_settings().memoryguard_encryption_key
        cls._derive_keys((target or "").strip())
        return True

    def encrypt(self, plaintext: str, associated_data: bytes | None = None) -> str:
        """Encrypt plaintext string into an authenticated AES-256-GCM payload."""
        if plaintext is None:
            raise ValueError("Cannot encrypt None plaintext.")
        nonce = os.urandom(12)
        ciphertext = self._aesgcm.encrypt(nonce, plaintext.encode("utf-8"), associated_data)
        encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("utf-8")
        return f"{_AESGCM_PREFIX}{encoded}"

    def decrypt(self, ciphertext: str, associated_data: bytes | None = None) -> str:
        """Decrypt and verify integrity tag of an encrypted payload (authorized internal callers only)."""
        if not ciphertext:
            raise EncryptionDecryptionError("Empty ciphertext payload.")

        if ciphertext.startswith(_AESGCM_PREFIX):
            token_b64 = ciphertext[len(_AESGCM_PREFIX) :]
            try:
                raw = base64.urlsafe_b64decode(token_b64.encode("utf-8"))
                if len(raw) < 28:  # 12-byte nonce + 16-byte GCM tag minimum
                    raise EncryptionDecryptionError("Malformed AES-256-GCM payload.")
                nonce, encrypted_bytes = raw[:12], raw[12:]
                plaintext_bytes = self._aesgcm.decrypt(nonce, encrypted_bytes, associated_data)
                return plaintext_bytes.decode("utf-8")
            except InvalidTag as exc:
                logger.error("AES-256-GCM authentication tag verification failed.")
                raise EncryptionDecryptionError("Ciphertext authentication tag verification failed.") from exc
            except EncryptionDecryptionError:
                raise
            except Exception as exc:
                logger.error("AES-256-GCM decryption failed safely.")
                raise EncryptionDecryptionError("Ciphertext integrity check failed.") from exc

        # Backward compatibility for legacy Fernet payloads
        try:
            decrypted = self._legacy_fernet.decrypt(ciphertext.encode("utf-8"))
            return decrypted.decode("utf-8")
        except (InvalidToken, Exception) as exc:
            logger.error("Ciphertext authentication failed during authorized decryption.")
            raise EncryptionDecryptionError("Ciphertext integrity check failed.") from exc

    def encrypt_bytes(self, data: bytes, associated_data: bytes | None = None) -> bytes:
        """Encrypt raw file bytes at rest with AES-256-GCM and a format marker."""
        nonce = os.urandom(12)
        ciphertext = self._aesgcm.encrypt(nonce, data, associated_data)
        return _FILE_MAGIC + nonce + ciphertext

    def decrypt_bytes(self, blob: bytes, associated_data: bytes | None = None) -> bytes:
        """Decrypt file bytes stored at rest; supports legacy unencrypted files gracefully."""
        if not blob.startswith(_FILE_MAGIC):
            return blob
        payload = blob[len(_FILE_MAGIC) :]
        if len(payload) < 28:
            raise EncryptionDecryptionError("Malformed encrypted file payload.")
        nonce, encrypted_bytes = payload[:12], payload[12:]
        try:
            return self._aesgcm.decrypt(nonce, encrypted_bytes, associated_data)
        except InvalidTag as exc:
            logger.error("File encryption tag verification failed.")
            raise EncryptionDecryptionError("File integrity verification failed.") from exc

    def encryption_metadata(self) -> dict[str, Any]:
        return {
            "algorithm": self.ALGORITHM_NAME,
            "key_version": self.KEY_VERSION,
            "authenticated": True,
        }
