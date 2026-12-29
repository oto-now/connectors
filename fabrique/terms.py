"""Règle 38 : l'adresse des conditions d'utilisation du service d'un connecteur (`connector.terms`).

Un hôte la montre à la personne avant qu'elle branche son compte. Trois formes, une seule par connecteur :

- `terms: { url, checked_on }` : la page des conditions qui lient un client professionnel du service, et le jour où elle a
  été ouverte et lue ;
- `terms: { none: open_data }` : des données publiques librement réutilisables, sans conditions de service ;
  `terms: { none: no_terms }` : l'éditeur n'en publie pas, et c'est établi ;
- `terms: { none: not_found }` : la page n'a pas été trouvée ou reste à trancher. L'hôte montre alors son texte sans lien. Le
  connecteur est nommé, avec la raison, dans `connectors/terms_pending.yaml`. Cette liste ne fait que décroître
  (`fabrique/commits.py`) : un connecteur nouveau dit ses conditions.

La règle se juge avant le schéma, qui dit la même forme mais pas quoi écrire à la place. Les codes sont ceux des cas
communs (`connectors/_cases/terms.yaml`), jugés dans l'ordre de `REFUSALS`.
"""
from __future__ import annotations

import datetime
import pathlib
import re
from urllib.parse import parse_qsl, urlsplit

import yaml

from oto.connectors.rules.checks import DescriptionError

PENDING_NAME = "terms_pending.yaml"
PENDING_FILE = pathlib.PurePosixPath("connectors") / PENDING_NAME
NOT_FOUND = "not_found"
NONE = ("open_data", "no_terms", NOT_FOUND)
MAX_LENGTH = 300
#: Un nom de domaine en lettres latines simples, sans étiquette codée (`xn--`), qui montrerait un autre nom que le sien.
HOST = re.compile(r"(?:(?!xn--)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
#: Les caractères d'une adresse, sans blanc, ni barre inverse, ni accent : un caractère hors d'ASCII s'écrit `%XX`.
CHARACTERS = re.compile(r"[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
TRACKING = re.compile(r"utm_.*|gclid|fbclid|msclkid", re.IGNORECASE)
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

REFUSALS = (
    "terms_shape", "terms_none_unknown", "terms_url_too_long", "terms_url_characters", "terms_url_not_https",
    "terms_url_credentials", "terms_url_port", "terms_url_host", "terms_url_fragment", "terms_url_tracking",
    "terms_date_malformed", "terms_date_future",
)


def _url_refusal(url: str) -> tuple[str, str] | None:
    if len(url) > MAX_LENGTH:
        return "terms_url_too_long", f"url has {len(url)} characters, at most {MAX_LENGTH}: write the shortest address of the page"
    if CHARACTERS.fullmatch(url) is None:
        return "terms_url_characters", "url has a character an address does not hold as such (space, accent, backslash): percent-encode it"
    if not url.startswith("https://"):
        return "terms_url_not_https", "url must start with https://"
    try:
        parts = urlsplit(url)
    except ValueError:
        return "terms_url_host", "url has no readable domain: write a plain lowercase domain name (www.example.com)"
    if "@" in parts.netloc:
        return "terms_url_credentials", "url carries an identifier before its domain: write https:// then the domain"
    if ":" in parts.netloc and "[" not in parts.netloc:
        return "terms_url_port", "url carries a port: write the domain alone"
    if HOST.fullmatch(parts.netloc) is None or len(parts.netloc) > 253:
        return "terms_url_host", (f"the domain {parts.netloc!r} must be a plain lowercase domain name (www.example.com), "
                                  "neither an IP address nor an xn-- name")
    if "#" in url:
        return "terms_url_fragment", "url carries a fragment: stop before #, the page itself is the address"
    tracking = [name for name, _ in parse_qsl(parts.query, keep_blank_values=True) if TRACKING.fullmatch(name)]
    if tracking:
        return "terms_url_tracking", f"url carries a tracking parameter ({', '.join(tracking)}): remove it"
    return None


def terms_refusal(terms: object, today: datetime.date | None = None) -> tuple[str, str] | None:
    """Le premier refus de `terms`, son code et ce qu'il faut écrire ; `None` quand la forme est admise."""
    if isinstance(terms, dict) and set(terms) == {"none"}:
        if terms["none"] in NONE:
            return None
        return "terms_none_unknown", (f"none is one of {', '.join(NONE)}: open_data for public data free to reuse, no_terms when "
                                      f"the publisher has none, not_found for a connector that {PENDING_FILE} names")
    if not isinstance(terms, dict) or set(terms) != {"url", "checked_on"} or not isinstance(terms["url"], str):
        return "terms_shape", ('write { url: "https://…", checked_on: "YYYY-MM-DD" }, both of them, or '
                               "{ none: open_data | no_terms | not_found }, alone")
    refusal = _url_refusal(terms["url"])
    if refusal is not None:
        return refusal
    malformed = ("terms_date_malformed", 'checked_on is the day the page was read, a quoted date: "YYYY-MM-DD"')
    checked_on = terms["checked_on"]
    if not isinstance(checked_on, str) or DATE.fullmatch(checked_on) is None:
        return malformed
    try:
        day = datetime.date.fromisoformat(checked_on)
    except ValueError:
        return malformed
    # Un jour de marge : la date du rédacteur peut précéder celle de la machine qui contrôle.
    latest = (today or datetime.datetime.now(datetime.timezone.utc).date()) + datetime.timedelta(days=1)
    if day > latest:
        return "terms_date_future", f"checked_on {checked_on} is in the future: write the day the page was read"
    return None


def parse_pending(text: str) -> dict[str, str]:
    """Le contenu de `connectors/terms_pending.yaml` : chaque connecteur dont l'adresse reste à trancher, et pourquoi."""
    data = yaml.safe_load(text)
    pending = data.get("pending") if isinstance(data, dict) and set(data) == {"pending"} else None
    if not isinstance(pending, dict) or not all(
            isinstance(name, str) and isinstance(reason, str) and reason.strip() for name, reason in pending.items()):
        raise DescriptionError(f"{PENDING_FILE}: expects pending alone, which maps each connector to its reason, a non-empty text")
    return pending


def load_pending(root: pathlib.Path) -> dict[str, str]:
    """La liste d'attente du dossier `connectors/` ; vide sans fichier."""
    path = root / PENDING_NAME
    return parse_pending(path.read_text(encoding="utf-8")) if path.is_file() else {}


def check_terms(connector: dict, pending: dict[str, str], where: str) -> None:
    """Un connecteur partagé dit ses conditions ; `not_found` et la liste d'attente vont ensemble, jamais l'un sans l'autre."""
    waits = connector.get("name") in pending
    if "terms" not in connector:
        raise DescriptionError(
            f'{where}: connector.terms: terms_missing: write terms: {{ url: "https://…", checked_on: "YYYY-MM-DD" }}, the page '
            "of the service's terms that bind a business customer, opened and read that day; or terms: { none: open_data } "
            "or { none: no_terms }" + (f"; or {{ none: not_found }}, as {PENDING_FILE} names it" if waits else "")
        )
    refusal = terms_refusal(connector["terms"])
    if refusal is not None:
        raise DescriptionError(f"{where}: connector.terms: {refusal[0]}: {refusal[1]}")
    not_found = connector["terms"].get("none") == NOT_FOUND
    if not_found and not waits:
        raise DescriptionError(f"{where}: connector.terms: not_found is for the connectors {PENDING_FILE} names: find the page, "
                               "opened and read at the publisher's")
    if waits and not not_found:
        raise DescriptionError(f"{where}: connector.terms is written: drop {connector['name']!r} from {PENDING_FILE}")


def check_pending(pending: dict[str, str], names: set[str]) -> None:
    """La liste d'attente ne nomme que des connecteurs décrits."""
    unknown = sorted(set(pending) - names)
    if unknown:
        raise DescriptionError(f"{PENDING_FILE}: no description named {', '.join(unknown)}: drop it")
