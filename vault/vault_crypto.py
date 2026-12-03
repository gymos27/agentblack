"""
AgentBlack Vault — Cryptography Engine
========================================
AES-256-GCM encryption with a two-tier key model:

  Tier A — PIN key  (user must type 16-char PIN to derive)
      Protects: passwords, phone numbers, backup codes
      Cleared from memory immediately after every vault operation.

  Tier B — Machine key  (derived from VAULT_MACHINE_SECRET in .env)
      Protects: Gmail API keys
      Always available to the agent — no PIN prompt for Gmail calls.

PIN format  (enforced):  15 digits  +  1 symbol  =  16 chars total
  Valid symbols: ! @ # $ % ^ & * _ - + =
  Symbol can be in any position (e.g., 1!23456789012345 is valid)

Account passwords stored in the vault have NO format restrictions.
Symbols, letters, digits, special chars — any position, any combination.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
from typing import Tuple

logger = logging.getLogger("agent_black.vault.crypto")

# ── Dependency check ──────────────────────────────────────────────────────────
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes as _hashes

    _CRYPTO_OK = True
except ImportError:  # pragma: no cover
    _CRYPTO_OK = False
    logger.critical(
        "VAULT: 'cryptography' package missing — run: pip install cryptography"
    )

# Valid symbols for PIN (any position allowed)
PIN_SYMBOLS: frozenset = frozenset("!@#$%^&*_-+=")
PIN_LENGTH = 16
PIN_DIGIT_COUNT = 15  # At least 15 digits in PIN
_PBKDF2_PIN_ITERS = 600_000   # OWASP 2024 recommendation for PIN key
_PBKDF2_VERIFY_ITERS = 100_000
_PBKDF2_MACHINE_ITERS = 100_000
_MACHINE_SALT = b"agentblack_machine_key_v1_fixed_salt"


# ── PIN validation ────────────────────────────────────────────────────────────

def validate_pin_format(pin: str) -> Tuple[bool, str]:
    """
    Validate PIN format: 16 characters total.
    Must contain exactly 15 digits and exactly 1 symbol (any position).
    Symbol must be one of: ! @ # $ % ^ & * _ - + =

    Returns (is_valid: bool, message: str).
    """
    if not pin:
        return False, "PIN cannot be empty."
    if len(pin) != PIN_LENGTH:
        return False, f"PIN must be exactly {PIN_LENGTH} characters. Got {len(pin)}."

    digit_count = sum(1 for ch in pin if ch.isdigit())
    symbol_count = sum(1 for ch in pin if ch in PIN_SYMBOLS)
    invalid_chars = [ch for ch in pin if not ch.isdigit() and ch not in PIN_SYMBOLS]

    if invalid_chars:
        return False, (
            f"PIN contains invalid characters: {invalid_chars}. "
            f"Only digits (0-9) and symbols ({' '.join(sorted(PIN_SYMBOLS))}) are allowed."
        )
    if digit_count != PIN_DIGIT_COUNT:
        return False, f"PIN must have exactly {PIN_DIGIT_COUNT} digits. Got {digit_count}."
    if symbol_count != 1:
        return False, f"PIN must have exactly 1 symbol. Got {symbol_count}."

    return True, "Valid PIN."


# ── Salt ─────────────────────────────────────────────────────────────────────

def generate_salt() -> bytes:
    """Generate 32 cryptographically random bytes for use as a salt."""
    return secrets.token_bytes(32)


# ── Key derivation ────────────────────────────────────────────────────────────

def derive_pin_key(pin: str, salt: bytes) -> bytes:
    """
    Derive a 256-bit AES key from the user PIN using PBKDF2-HMAC-SHA256.
    600,000 iterations — OWASP 2024 standard.
    Each call is intentionally slow to resist brute-force.
    """
    _assert_crypto()
    kdf = PBKDF2HMAC(
        algorithm=_hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=_PBKDF2_PIN_ITERS,
    )
    return kdf.derive(pin.encode("utf-8"))


def derive_machine_key() -> bytes:
    """
    Derive a 256-bit AES key from VAULT_MACHINE_SECRET environment variable.
    Used for Gmail API keys — no PIN required for read access.
    Falls back to a warning default if env var not set (safe for dev, bad for prod).
    """
    _assert_crypto()
    secret = os.environ.get("VAULT_MACHINE_SECRET", "")
    if not secret:
        logger.warning(
            "VAULT: VAULT_MACHINE_SECRET not set in .env — "
            "Gmail API keys use a weak default key. Set this variable!"
        )
        secret = "agentblack_default_insecure_machine_secret_please_change"
    kdf = PBKDF2HMAC(
        algorithm=_hashes.SHA256(),
        length=32,
        salt=_MACHINE_SALT,
        iterations=_PBKDF2_MACHINE_ITERS,
    )
    return kdf.derive(secret.encode("utf-8"))


# ── PIN verification hash (separate from encryption key) ─────────────────────

def hash_pin_for_verification(pin: str, salt: bytes) -> str:
    """
    Produce a verifiable hash of the PIN stored in Firebase for PIN checking.
    Uses a different salt suffix than key derivation so the hash can't be used
    to recover the encryption key.

    Returns base64-encoded hash string.
    """
    verify_salt = salt + b"_agentblack_pin_verify_suffix"
    raw = hashlib.pbkdf2_hmac(
        "sha256", pin.encode("utf-8"), verify_salt, _PBKDF2_VERIFY_ITERS
    )
    return base64.b64encode(raw).decode("utf-8")


def verify_pin(pin: str, salt: bytes, stored_hash: str) -> bool:
    """Return True if pin matches the stored verification hash."""
    return hash_pin_for_verification(pin, salt) == stored_hash


# ── Encryption / Decryption ───────────────────────────────────────────────────

def encrypt(plaintext: str, key: bytes) -> str:
    """
    Encrypt a plaintext string with AES-256-GCM.

    Each call generates a fresh random 12-byte nonce so the same plaintext
    always produces different ciphertext — safe for repeated encryption.

    Returns base64-encoded string: [12-byte nonce][GCM ciphertext+tag]
    """
    _assert_crypto()
    nonce = secrets.token_bytes(12)
    aesgcm = AESGCM(key)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.b64encode(nonce + ciphertext).decode("utf-8")


def decrypt(ciphertext_b64: str, key: bytes) -> str:
    """
    Decrypt an AES-256-GCM ciphertext string produced by encrypt().

    Returns the original plaintext string.
    Raises cryptography.exceptions.InvalidTag if the key is wrong
    or the ciphertext was tampered with.
    """
    _assert_crypto()
    raw = base64.b64decode(ciphertext_b64.encode("utf-8"))
    nonce, ct = raw[:12], raw[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ct, None).decode("utf-8")


# ── Internal helpers ──────────────────────────────────────────────────────────

def _assert_crypto() -> None:
    if not _CRYPTO_OK:
        raise RuntimeError(
            "The 'cryptography' package is not installed. "
            "Run: pip install cryptography"
        )
