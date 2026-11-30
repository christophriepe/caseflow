import base64
import getpass
import hashlib
import hmac
import secrets

# scrypt cost for new hashes. n: CPU/memory cost, a power of 2 (doubling it doubles
# time and memory). r: block size; memory is about 128 * n * r bytes = 16 MB.
# p: parallelism, multiplies the time. About 40 ms per check. Stored in each hash,
# so they can be raised later without breaking old hashes.
N, R, P = 2**14, 8, 1
SALT_BYTES, HASH_BYTES = 16, 32
MIN_LENGTH = 12  # enforced by the command line tool only


def _b64(raw: bytes) -> str:
    """URL-safe base64 without '=' padding (only A-Z a-z 0-9 - _)."""
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    # OpenSSL caps scrypt memory at 32 MB by default; allow what these
    # parameters need (128 * n * r bytes) plus some headroom.
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p,
                          maxmem=2 * 128 * r * n + 1024 * 1024, dklen=length)


def hash_password(password: str) -> str:
    """New hash for ``password``, with a fresh random salt::

        scrypt:<n>:<r>:<p>:<salt>:<hash>

    salt and hash are URL-safe base64 without padding. No ``$``, spaces or quotes,
    so the value can go into .env / docker-compose as is. scrypt (hashlib, RFC 7914)
    is slow and memory-hard, which makes mass guessing expensive; bcrypt/Argon2
    would need an extra package and use ``$``.
    """
    salt = secrets.token_bytes(SALT_BYTES)
    digest = _scrypt(password, salt, N, R, P, HASH_BYTES)
    return f"scrypt:{N}:{R}:{P}:{_b64(salt)}:{_b64(digest)}"


def check_format(stored: str) -> None:
    """Raise ValueError if ``stored`` is not a hash made by hash_password().

    Used at startup, so a plain password pasted into PULSENOTE_PASSWORD_HASH
    stops the server instead of locking everyone out.
    """
    parts = stored.split(":")
    if len(parts) != 6 or parts[0] != "scrypt":
        raise ValueError("expected scrypt:<n>:<r>:<p>:<salt>:<hash> (create it with: python3 -m app.passwords)")
    int(parts[1]), int(parts[2]), int(parts[3])
    _unb64(parts[4]), _unb64(parts[5])


def verify_password(password: str, stored: str) -> bool:
    """True if ``password`` matches ``stored``.

    Recomputes scrypt with the salt and parameters from ``stored`` and compares
    the results in constant time (``hmac.compare_digest``), so the response
    time does not reveal how many bytes matched. A malformed ``stored`` value
    gives False, never an exception. Blocking: about 40 ms.
    """
    try:
        _, n, r, p, salt, expected = stored.split(":")
        expected_raw = _unb64(expected)
        actual = _scrypt(password, _unb64(salt), int(n), int(r), int(p), len(expected_raw))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected_raw)


if __name__ == "__main__":
    # python3 -m app.passwords: prints the PULSENOTE_PASSWORD_HASH=... line for .env
    first = getpass.getpass("New password: ")
    if first != getpass.getpass("Repeat: "):
        raise SystemExit("Passwords do not match")
    if len(first) < MIN_LENGTH:
        raise SystemExit(f"Use at least {MIN_LENGTH} characters")
    print(f"PULSENOTE_PASSWORD_HASH={hash_password(first)}")
