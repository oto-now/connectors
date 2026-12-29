"""The fallback encoding of a text a function renders as a file (`output.file.fallback_encoding`, docs/conception/fichiers.md).

A body that is not valid UTF-8 is converted before it is kept, so that the file reads. The common cases
(`connectors/_cases/text_encoding.json`) hold this reading and that of the host package to the same bytes.
"""
from __future__ import annotations

from typing import Optional

# The one fallback encoding, and the extensions it is for.
FALLBACK_ENCODING = "windows-1252"
TEXT_EXTENSIONS = ("txt", "csv", "md")

# The WHATWG table: Python's cp1252 refuses the five bytes that have no sign, which are the control character of the same
# number there.
_UNASSIGNED = (0x81, 0x8D, 0x8F, 0x90, 0x9D)
_TO_UTF8 = tuple((chr(byte) if byte in _UNASSIGNED else bytes((byte,)).decode("cp1252")).encode("utf-8")
                 for byte in range(256))
_UTF16_MARKS = (b"\xff\xfe", b"\xfe\xff")


def _is_utf8(content: bytes) -> bool:
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def as_utf8(content: bytes, max_bytes: int) -> Optional[bytes]:
    """`content` in UTF-8: itself when it is valid UTF-8, or when it is no Windows-1252 text (a null byte, a UTF-16 mark:
    its reader refuses it, as without a fallback); otherwise converted. `None`: the converted text is over `max_bytes`,
    counted before it is written."""
    if b"\x00" in content or content.startswith(_UTF16_MARKS) or _is_utf8(content):
        return content
    if sum(len(_TO_UTF8[byte]) for byte in content) > max_bytes:
        return None
    return b"".join(_TO_UTF8[byte] for byte in content)


def fallback_encoding_problem(file: dict) -> Optional[str]:
    """What is wrong with the `fallback_encoding` of an `output.file`, or `None`."""
    if "fallback_encoding" not in file:
        return None
    if file["fallback_encoding"] != FALLBACK_ENCODING:
        return f"fallback_encoding is {FALLBACK_ENCODING}"
    if file["from"] != "body":
        return "fallback_encoding is only for from: body"
    other = next((extension for extension in file.get("types", {}) if extension not in TEXT_EXTENSIONS), None)
    if other is not None:
        return f"fallback_encoding is only for text ({', '.join(TEXT_EXTENSIONS)}), not {other}"
    return None
