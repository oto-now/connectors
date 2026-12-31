"""The id Gmail's web page shows in its address is not an id of the API.

An API id is hexadecimal. The address of an open mail ends with another token
(`#inbox/FMfcgz…`), whose link to an API id Google does not document, and which for part
of the conversations holds none. It is refused with the way to find the mail, never
converted: a wrong guess would read, answer or trash another mail.
"""

import re
from typing import Optional

#: The letters of a web token: consonants only, never a digit, so no API id looks like one.
_TOKEN = re.compile(r"[BCDFGHJKLMNPQRSTVWXZbcdfghjklmnpqrstvwxz]{20,}")
_ADDRESS = re.compile(r"\s*(https?://|mail\.google\.com/|#)", re.IGNORECASE)
#: How Gmail writes its internal ids in some addresses (`permthid=thread-f:…`).
_INTERNAL = re.compile(r"\s*(thread|msg)-[a-z]:", re.IGNORECASE)

FIND_IT = ("Gmail's API does not know the address of a mail open in the browser, nor the id "
           "in it. Search for the mail by its sender, subject or date; for this exact "
           "mail, open its menu in Gmail, 'Show original', copy the Message ID, and search "
           "rfc822msgid: followed by it.")


def web_id_refusal(value: Optional[str], name: str) -> Optional[str]:
    """Why `value` cannot be the API id `name`; None when nothing says it comes from the
    web page. The value itself is not repeated: an address can carry a search."""
    if not isinstance(value, str):
        return None
    if _ADDRESS.match(value) or _INTERNAL.match(value) or _TOKEN.fullmatch(value.strip()):
        return f"{name} comes from Gmail's web page, not from its API. {FIND_IT}"
    return None
