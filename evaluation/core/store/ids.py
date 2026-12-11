"""ULID identifiers: 48-bit millisecond time + 80 random bits, Crockford base32.

Ids made in one process are strictly increasing (monotonic) even inside one
millisecond or when the clock steps back.
"""
import os
import threading
import time

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_DECODE = {c: i for i, c in enumerate(ALPHABET)}

_lock = threading.Lock()
_last_ms = -1
_last_rand = 0


def _encode(value, length):
    chars = []
    for _ in range(length):
        chars.append(ALPHABET[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid():
    """Return a new 26-character ULID string."""
    global _last_ms, _last_rand
    with _lock:
        ms = int(time.time() * 1000)
        if ms <= _last_ms:
            ms = _last_ms
            rand = _last_rand + 1
            if rand >= 1 << 80:
                ms += 1
                rand = int.from_bytes(os.urandom(10), "big")
        else:
            rand = int.from_bytes(os.urandom(10), "big")
        _last_ms, _last_rand = ms, rand
    return _encode(ms, 10) + _encode(rand, 16)


def is_ulid(value):
    return (isinstance(value, str) and len(value) == 26
            and all(c in _DECODE for c in value.upper()) and value[0] <= "7")


def ulid_ms(value):
    """Return the millisecond timestamp encoded in a ULID."""
    if not is_ulid(value):
        raise ValueError("not a ULID: %r" % (value,))
    out = 0
    for c in value[:10].upper():
        out = (out << 5) | _DECODE[c]
    return out
