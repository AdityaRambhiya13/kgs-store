"""Strict Indian phone normalization, fake/junk number blocking, and OTP helpers."""
import hashlib
import hmac
import re
import secrets
from typing import Optional


_KNOWN_FAKE_NUMBERS = {
    "9876543210",
    "9999999999",
    "8888888888",
    "7777777777",
    "6666666666",
    "9123456789",
    "9012345678",
    "8765432109",
    "7654321098",
    "6543210987",
    "9000000000",
    "8000000000",
    "7000000000",
    "6000000000",
}


def normalize_indian_phone(raw: Optional[str]) -> str:
    """Return a clean 10-digit Indian mobile number, or empty string if invalid."""
    if not raw:
        return ""
    digits = re.sub(r"\D", "", str(raw))
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return digits


def to_whatsapp_e164(phone: Optional[str]) -> str:
    """Convert Indian phone to Meta/BSP digits-only E.164 format (91XXXXXXXXXX)."""
    ten = normalize_indian_phone(phone)
    return f"91{ten}" if len(ten) == 10 else re.sub(r"\D", "", str(phone or ""))


def is_junk_phone(phone: str) -> bool:
    """Detect obviously fake/placeholder Indian mobile numbers (e.g., 9999999999, 1234567890)."""
    digits = normalize_indian_phone(phone)
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        return True
    if digits in _KNOWN_FAKE_NUMBERS:
        return True
    # All identical digits
    if len(set(digits)) == 1:
        return True
    # Only 2 unique digits with a long run (e.g., 9999999998 or 9898989898)
    if len(set(digits)) <= 2:
        return True
    # Repeating 2-digit or 5-digit pattern
    if digits[:2] * 5 == digits or digits[:5] * 2 == digits:
        return True
    # Strictly ascending or descending run of >= 7 digits
    diffs = [int(digits[i + 1]) - int(digits[i]) for i in range(9)]
    for run_val in (1, -1):
        streak = 0
        for d in diffs:
            streak = streak + 1 if d == run_val else 0
            if streak >= 6:
                return True
    return False


def validate_real_indian_phone(raw: str) -> str:
    """Validate and return clean 10-digit mobile number, raising ValueError if fake/invalid."""
    digits = normalize_indian_phone(raw)
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ValueError("Please enter a valid 10-digit Indian mobile number starting with 6–9.")
    if is_junk_phone(digits):
        raise ValueError("That phone number looks like a placeholder. Please enter your real WhatsApp/mobile number.")
    return digits


def generate_otp_code(length: int = 6) -> str:
    """Generate a cryptographically random numeric OTP."""
    low = 10 ** (length - 1)
    span = 9 * low
    return str(secrets.randbelow(span) + low)


def generate_verify_link_code() -> str:
    """Generate a short human-readable token for incoming WhatsApp tap-to-verify."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    return "VERIFY-" + "".join(secrets.choice(alphabet) for _ in range(6))


def hash_otp(code: str, salt: Optional[str] = None) -> str:
    """Hash an OTP with a per-code random salt (SHA-256) for safe short-TTL storage."""
    s = salt or secrets.token_hex(16)
    digest = hashlib.sha256(f"{s}:{code.strip().upper()}".encode("utf-8")).hexdigest()
    return f"{s}${digest}"


def verify_otp_hash(code: str, stored_hash: str) -> bool:
    """Constant-time verification of a salted OTP hash."""
    if not code or not stored_hash or "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = hashlib.sha256(f"{salt}:{code.strip().upper()}".encode("utf-8")).hexdigest()
    return hmac.compare_digest(actual, expected)
