"""sha256 helpers."""
import hashlib


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_text(text):
    """Hash of the UTF-8 bytes of `text`."""
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
