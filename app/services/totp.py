"""Time-based one-time passwords (RFC 6238), compatible with Google
Authenticator, Microsoft Authenticator, Authy, etc. Standard library only."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def generate_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret, counter, digits=6):
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded.upper())
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** digits).zfill(digits)


def now_code(secret, at=None, step=30):
    return _code(secret, int((at or time.time()) // step))


def verify(secret, code, at=None, step=30, window=1):
    code = (code or "").strip().replace(" ", "")
    if not secret or not code.isdigit() or len(code) != 6:
        return False
    counter = int((at or time.time()) // step)
    return any(hmac.compare_digest(_code(secret, counter + d), code)
               for d in range(-window, window + 1))


def provisioning_uri(secret, account, issuer):
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}"
            f"?secret={secret}&issuer={quote(issuer)}&digits=6&period=30")


def format_secret(secret):
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
