"""Règle 44 : ce qu'un consentement (`oauth2_user`) envoie au fournisseur (docs/conception/compte.md, « Ce que le
fournisseur veut recevoir »). Le schéma dit la forme ; ici, ce qu'il ne sait pas dire.

`REFUSALS`, jugés dans cet ordre, pour chaque accès :

- `consent_scopes_missing` : des droits (`scopes`, ou `access_levels`), ou `no_scopes: true` ; ne rien en dire ne se devine pas ;
- `consent_no_scopes_with` : `no_scopes` ne va ni avec les droits d'une adresse d'identité, ni avec `granted_scopes_path` ;
- `consent_header_reserved` : un en-tête constant n'authentifie pas et ne dit ni l'hôte, ni la forme du corps ;
- `consent_requires_twice` : un chemin d'`identity.requires` ne se dit qu'une fois ;
- `consent_introspect_settings` : l'introspection ne va qu'avec des adresses fixes ;
- `consent_introspect_host` : elle est à l'hôte de `token_url`, le secret du client ne partant qu'à un seul hôte.

Le paquet de l'hôte juge les mêmes, le premier excepté : sans `scopes`, il ne demande aucun droit, comme avant.
"""
from __future__ import annotations

from urllib.parse import urlsplit

from oto.connectors.rules.checks import DescriptionError

REFUSALS = ("consent_scopes_missing", "consent_no_scopes_with", "consent_header_reserved", "consent_requires_twice",
            "consent_introspect_settings", "consent_introspect_host")

RESERVED_HEADERS = frozenset({"authorization", "proxy-authorization", "cookie", "host", "content-type", "content-length",
                              "transfer-encoding", "connection", "accept"})


def consent_forms_refusal(connector: dict) -> tuple[str, str] | None:
    """Le premier refus de la règle 44, son code et ce qu'il faut écrire ; `None` quand la forme est admise."""
    auth = connector["auth"]
    if auth["kind"] != "oauth2_user":
        return None
    identity = auth["identity"]
    if not {"scopes", "access_levels", "no_scopes"} & set(auth):
        return "consent_scopes_missing", "auth declares scopes, access_levels, or no_scopes: true for a provider without scopes"
    if "no_scopes" in auth and ("scopes" in identity or "granted_scopes_path" in auth):
        return "consent_no_scopes_with", "no_scopes goes neither with the scopes of an identity address nor with granted_scopes_path"
    for at, headers in (("token_headers", auth.get("token_headers", {})), ("revoke.headers", auth.get("revoke", {}).get("headers", {}))):
        names = [name.lower() for name in headers]
        taken = next((name for name in names if name in RESERVED_HEADERS or names.count(name) > 1), None)
        if taken is not None:
            return "consent_header_reserved", f"auth.{at}: {taken!r} is set by the host, or given twice"
    paths = [required["path"] for required in identity.get("requires", [])]
    twice = next((path for path in paths if paths.count(path) > 1), None)
    if twice is not None:
        return "consent_requires_twice", f"auth.identity.requires: {twice!r} is given twice"
    if "introspect" not in identity:
        return None
    if connector.get("settings") or "token_url" not in auth:
        return "consent_introspect_settings", "auth.identity.introspect goes with fixed addresses only, without settings"
    if urlsplit(identity["introspect"]).netloc != urlsplit(auth["token_url"]).netloc:
        return "consent_introspect_host", "auth.identity.introspect must be on the host of token_url: the client secret goes to one host only"
    return None


def check_consent_forms(connector: dict, where: str) -> None:
    """Règle 44 : voir l'en-tête du module."""
    refusal = consent_forms_refusal(connector)
    if refusal is not None:
        code, message = refusal
        raise DescriptionError(f"{where}: {message} ({code})")
