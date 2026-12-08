"""Application-level field encryption (envelope encryption).

* Each user gets a random 256-bit data key, stored wrapped (AES-256-GCM) under the master key.
  The master key lives only in the environment, never in the database.
* Private fields (a contact's handle and notes) are encrypted with the owner's data key.
* The row id and field name are bound in as associated data, so a ciphertext copied to another
  row or column fails to decrypt instead of silently showing the wrong person's notes.

A database dump or backup on its own therefore reveals no handles or notes.
"""

from __future__ import annotations

import os
import uuid
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings

_VERSION = b"\x01"
_NONCE = 12
_WRAP_AAD = b"stayclose:data-key:v1"


class DecryptionError(Exception):
    pass


class FieldCrypto:
    def __init__(self, master_key: bytes) -> None:
        if len(master_key) != 32:
            raise ValueError("master key must be 32 bytes")
        self._master = AESGCM(master_key)

    def new_wrapped_data_key(self) -> bytes:
        return self._seal(self._master, AESGCM.generate_key(bit_length=256), _WRAP_AAD)

    def unwrap(self, wrapped: bytes) -> bytes:
        return self._open(self._master, wrapped, _WRAP_AAD)

    def for_key(self, wrapped_data_key: bytes) -> UserCipher:
        return UserCipher(self.unwrap(wrapped_data_key))

    @staticmethod
    def _seal(aead: AESGCM, plaintext: bytes, aad: bytes) -> bytes:
        nonce = os.urandom(_NONCE)
        return _VERSION + nonce + aead.encrypt(nonce, plaintext, aad)

    @staticmethod
    def _open(aead: AESGCM, blob: bytes, aad: bytes) -> bytes:
        if not blob or blob[:1] != _VERSION:
            raise DecryptionError("unknown ciphertext version")
        nonce, body = blob[1 : 1 + _NONCE], blob[1 + _NONCE :]
        try:
            return aead.decrypt(nonce, body, aad)
        except Exception as exc:  # InvalidTag
            raise DecryptionError("ciphertext failed authentication") from exc


class UserCipher:
    """Encrypts and decrypts fields for one user, with their data key unwrapped once."""

    def __init__(self, data_key: bytes) -> None:
        self._aead = AESGCM(data_key)

    def encrypt(self, plaintext: str | None, aad: str) -> bytes | None:
        if plaintext is None or plaintext == "":
            return None
        return FieldCrypto._seal(self._aead, plaintext.encode("utf-8"), aad.encode("utf-8"))

    def decrypt(self, blob: bytes | None, aad: str) -> str | None:
        if blob is None:
            return None
        return FieldCrypto._open(self._aead, blob, aad.encode("utf-8")).decode("utf-8")


def contact_aad(contact_id: uuid.UUID, field: str) -> str:
    return f"tracked_contact:{contact_id}:{field}"


@lru_cache
def get_crypto() -> FieldCrypto:
    return FieldCrypto(get_settings().master_key_bytes())
