"""What the engine runs, and the named refusal of the rest, judged before anything is sent.

Not run, to be written on demand (oto-now/connectors#206, lot 5): the files of a multipart body (`call.files`, and a
multipart/related body, `call.multipart`, oto-now/connectors#333), a file encoded in a JSON body (`call.inline_files`,
oto-now/connectors#327), a message built from arguments (`call.message`, oto-now/connectors#333), a rendered file
(`output.file`), a background job (`background`), the
identity of a linked account (`connector.account_identity`), the organization kept with an OAuth application and sent on
every call (`auth.organization_header`: the host holds it, and the engine would leave it out), and a function written by hand (`handwritten`, no `call`).
A function that declares one is refused whole, never called halfway. The consent of a person (`auth.kind: oauth2_user`) is
run with the access token the host passes: the consent itself and its renewal stay with the host.
"""
from __future__ import annotations

from .errors import Unsupported

#: The kinds of `auth` the engine signs.
AUTH_KINDS = ("none", "api_key", "bearer", "basic", "oauth2_user", "oauth2_client_credentials", "oauth2_refresh_token",
              "oauth2_jwt_bearer", "session_login")


def refuse_unsupported(description: dict, fn: dict) -> None:
    """`Unsupported` naming the first form of the function or its connector that the engine does not run."""
    connector = description["connector"]
    where = f"{connector['name']}.{fn['name']}"
    kind = connector["auth"]["kind"]
    if kind not in AUTH_KINDS:
        raise Unsupported(f"{where}: auth {kind} is not run by the Python engine (it runs {', '.join(AUTH_KINDS)}).")
    if "account_identity" in connector:
        raise Unsupported(f"{where}: the identity of a linked account (account_identity) is not run by the Python engine.")
    if "organization_header" in connector["auth"]:
        raise Unsupported(f"{where}: the organization sent on every call (auth.organization_header) is not run by the Python engine.")
    if "call" not in fn:
        raise Unsupported(f"{where}: a function without call (handwritten) is not run by the Python engine.")
    if "multipart" in fn["call"]:
        raise Unsupported(f"{where}: a multipart/related body (call.multipart) is not run by the Python engine.")
    if "files" in fn["call"]:
        raise Unsupported(f"{where}: a multipart body (call.files) is not run by the Python engine.")
    if "inline_files" in fn["call"]:
        raise Unsupported(f"{where}: a file encoded in a JSON body (call.inline_files) is not run by the Python engine.")
    if "message" in fn["call"]:
        raise Unsupported(f"{where}: a message built from arguments (call.message) is not run by the Python engine.")
    if "file" in (fn.get("output") or {}):
        raise Unsupported(f"{where}: a rendered file (output.file) is not run by the Python engine.")
    if fn.get("background"):
        raise Unsupported(f"{where}: a background function is not run by the Python engine.")
