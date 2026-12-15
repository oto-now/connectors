"""Les cas communs du jeton de rafraîchissement : `connectors/_cases/refresh_token.yaml`, joués par le paquet de l'hôte.

`auth.kind: oauth2_refresh_token` (`docs/conception/compte.md`) : le compte apporte son propre client OAuth (identifiant
et secret) et un jeton de rafraîchissement émis pour lui ; l'hôte l'échange au point de jeton contre un jeton d'accès,
posé sur chaque appel derrière `auth.prefix` (`Bearer ` par défaut). Les en-têtes du connecteur qui citent un réglage du
compte (`connector.headers`, `{nom}`) s'y jouent aussi, résolus sur les réglages du compte.

Un cas porte les blocs `auth`, `credential`, et au besoin `settings` et `headers`, en forme source, la valeur de chaque
champ (`values`) et de chaque réglage (`setting_values`), une horloge (`now`), et attend la requête de jeton exacte, la
réponse simulée et ce qu'elle donne : les en-têtes de l'appel et l'échéance, ou un refus nommé.

La fabrique contrôle chaque cas comme le compte d'une description (le schéma, puis les règles, les règles 2 et 6
comprises), puis écrit `ts/src/refresh-token-cases.ts`. En Python, rien : `tests/test_refresh_token_cases.py` joue les
cas contre le moteur de la lib (`oto.connectors.engine`), devant un faux point de jeton.

`python -m fabrique --check` échoue quand le module TypeScript commité ne suit plus le fichier.
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .auth_cases import description as auth_description
from .descriptions import CONNECTORS, REPO, DescriptionError, check_rules, check_schema
from .typescript import HEADER, _auth, _credential_field, js, js_block

CASES = CONNECTORS / "_cases" / "refresh_token.yaml"
OUTPUT_NAME = "refresh-token-cases.ts"
CONNECTOR = "refresh_token_cases"
TOKEN_REFUSALS = ("credential_rejected", "upstream_error")
CONTENT_TYPES = {"form": "application/x-www-form-urlencoded", "json": "application/json"}

_STRINGS = {"type": "object", "additionalProperties": {"type": "string"}}
_LOWER_NAMES = {"type": "object", "propertyNames": {"pattern": "^[a-z0-9-]+$"}, "additionalProperties": {"type": "string"}}

# La forme d'un fichier de cas ; `auth`, `credential`, `settings` et `headers` se valident ensuite comme le bloc d'une
# description.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["cases"],
    "properties": {
        "cases": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "auth", "credential", "values", "now", "token_request", "token_answer", "outcome"],
                "properties": {
                    "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
                    "auth": {"type": "object", "required": ["kind"], "properties": {"kind": {"const": "oauth2_refresh_token"}}},
                    "credential": {"type": "array"},
                    "settings": {"type": "array"},
                    "headers": {"type": "object"},
                    "values": _STRINGS,
                    "setting_values": _STRINGS,
                    "now": {"type": "integer", "minimum": 0},
                    "token_request": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["url", "content_type", "body"],
                        "properties": {
                            "url": {"type": "string"},
                            "content_type": {"enum": list(CONTENT_TYPES.values())},
                            "authorization": {"type": "string"},
                            "body": {"oneOf": [{"type": "string"}, _STRINGS]},
                        },
                    },
                    "token_answer": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["status", "headers", "body"],
                        "properties": {"status": {"type": "integer"}, "headers": _STRINGS, "body": {}},
                    },
                    "outcome": {
                        "oneOf": [
                            {"type": "object", "additionalProperties": False, "required": ["headers", "expires_at"],
                             "properties": {"headers": _LOWER_NAMES, "expires_at": {"type": "integer"}}},
                            {"type": "object", "additionalProperties": False, "required": ["refusal"],
                             "properties": {"refusal": {"enum": list(TOKEN_REFUSALS)}}},
                        ],
                    },
                },
            },
        },
    },
}


@dataclass(frozen=True)
class RefreshTokenCases:
    path: pathlib.Path
    cases: list[dict]


def _relative(path: pathlib.Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def description(case: dict) -> dict:
    """La description minimale qui porte le compte d'un cas : ses blocs `auth`, `credential`, `settings` et `headers`,
    une lecture sans coût."""
    described = auth_description(case)
    for key in ("settings", "headers"):
        if key in case:
            described["connector"][key] = case[key]
    return described


def token_url(case: dict) -> str:
    """L'adresse de jeton du compte d'un cas : `token_url`, ou celle que `token_urls` donne à la valeur du réglage."""
    auth = case["auth"]
    if "token_url" in auth:
        return auth["token_url"]
    return auth["token_urls"]["values"][case["setting_values"][auth["token_urls"]["setting"]]]


def _check_case(case: dict, at: str) -> None:
    checked = description(case)
    check_schema(checked, at)
    check_rules(checked, at)
    fields = sorted(field["name"] for field in case["credential"])
    if sorted(case["values"]) != fields:
        raise DescriptionError(f"{at}: values give exactly one value to each credential field ({', '.join(fields)})")
    settings = sorted(setting["name"] for setting in case.get("settings", []))
    if sorted(case.get("setting_values", {})) != settings:
        raise DescriptionError(f"{at}: setting_values give exactly one value to each setting ({', '.join(settings) or 'none'})")
    request = case["token_request"]
    if request["url"] != token_url(case):
        raise DescriptionError(f"{at}: token_request.url is not the token address of the account")
    if request["content_type"] != CONTENT_TYPES[case["auth"]["token_request"]]:
        raise DescriptionError(f"{at}: token_request.content_type does not follow auth.token_request")
    if isinstance(request["body"], str) != (case["auth"]["token_request"] == "form"):
        raise DescriptionError(f"{at}: token_request.body is a text for a form, an object for JSON")
    if ("authorization" in request) != (case["auth"]["client_auth"] == "basic"):
        raise DescriptionError(f"{at}: token_request.authorization is given with client_auth basic, and only then")


def load(path: pathlib.Path = CASES) -> RefreshTokenCases:
    """Le fichier lu, sa forme contrôlée, chaque cas contrôlé comme le compte d'une description."""
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(iter(sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(e.absolute_path))), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the refresh token cases form at {at}: {error.message}")
    names = [case["name"] for case in data["cases"]]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise DescriptionError(f"{where}: case name(s) declared twice: {', '.join(twice)}")
    for case in data["cases"]:
        _check_case(case, f"{where}: case {case['name']}")
    return RefreshTokenCases(path=path, cases=data["cases"])


TYPES = '''
/**
 * A common case of a refresh token held by the account (connectors/_cases/refresh_token.yaml): the auth block, the
 * credential, the settings and the connector headers of a connector (settings and headers may cite one another), the
 * value of each credential field and of each setting, the clock (seconds since the epoch), the one token request
 * expected (a form as text, its pairs in order, or a JSON object; `authorization` with client_auth basic only), the
 * simulated answer, and what it gives: the headers of the call (names in lowercase) and the expiry, or a refusal.
 */
export type RefreshTokenCase = {
  readonly name: string
  readonly auth: Auth
  readonly credential: readonly CredentialField[]
  readonly settings: readonly Setting[]
  readonly headers: ConstantHeaders
  readonly values: { readonly [field: string]: string }
  readonly settingValues: { readonly [setting: string]: string }
  readonly now: number
  readonly tokenRequest: {
    readonly url: string
    readonly contentType: "application/x-www-form-urlencoded" | "application/json"
    readonly authorization?: string
    readonly body: string | { readonly [key: string]: string }
  }
  readonly tokenAnswer: { readonly status: number; readonly headers: { readonly [header: string]: string }; readonly body: unknown }
  readonly outcome:
    | { readonly headers: { readonly [header: string]: string }; readonly expiresAt: number; readonly refusal?: never }
    | { readonly refusal: "credential_rejected" | "upstream_error"; readonly headers?: never; readonly expiresAt?: never }
}
'''


def _outcome(outcome: dict) -> dict:
    if "refusal" in outcome:
        return outcome
    return {"headers": outcome["headers"], "expiresAt": outcome["expires_at"]}


def _setting(setting: dict) -> dict:
    return {key: value for key, value in setting.items()}


def _case_source(case: dict) -> str:
    request = case["token_request"]
    token_request = {"url": request["url"], "contentType": request["content_type"]}
    if "authorization" in request:
        token_request["authorization"] = request["authorization"]
    token_request["body"] = request["body"]
    entries = [
        ("name", js(case["name"])),
        ("auth", _auth(CONNECTOR, case["auth"], 2)),
        ("credential", js([_credential_field(field) for field in case["credential"]])),
        ("settings", js([_setting(setting) for setting in case.get("settings", [])])),
        ("headers", js(case.get("headers", {}))),
        ("values", js_block(case["values"], 2)),
        ("settingValues", js(case.get("setting_values", {}))),
        ("now", js(case["now"])),
        ("tokenRequest", js_block(token_request, 2)),
        ("tokenAnswer", js_block(case["token_answer"], 2)),
        ("outcome", js(_outcome(case["outcome"]))),
    ]
    return "  {\n" + "\n".join(f"    {key}: {value}," for key, value in entries) + "\n  }"


def typescript_source(loaded: RefreshTokenCases) -> str:
    """`ts/src/refresh-token-cases.ts` : le type d'un cas et la liste des cas."""
    head = [HEADER.format(source=_relative(loaded.path)),
            'import type { Auth, ConstantHeaders, CredentialField, Setting } from "./types"']
    rows = ",\n".join(_case_source(case) for case in loaded.cases)
    return ("\n".join(head) + "\n" + TYPES
            + "\n/** The common cases of a refresh token held by the account, in the order of the file. */\n"
            + "export const refreshTokenCases: readonly RefreshTokenCase[] = [\n" + rows + ",\n]\n")
