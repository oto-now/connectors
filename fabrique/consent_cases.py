"""Les cas communs d'un consentement : `connectors/_cases/consent.yaml`, joués par le paquet de l'hôte, qui l'exécute.

Un cas porte un bloc `auth` en forme source, ce qui part au fournisseur (l'échange du code, le renouvellement, l'introspection,
le retrait) et ce qui se lit de ses réponses ; `refused`, ce que la règle 44 refuse ; `requirements`, ce que la réponse
d'identité doit dire ; `accesses`, l'accès par lequel un
compte s'ouvre (règle 25). La fabrique contrôle chaque `auth` comme celui d'une description et chaque refus par son code, puis
écrit `ts/src/consent-cases.ts`, que le paquet `ts/` expose sous `./consent-cases`. En Python, rien :
`tests/test_consent_cases.py` joue les accès contre le moteur de la lib, qui n'exécute pas de consentement.
"""
from __future__ import annotations

import copy
import pathlib
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

from .auth_cases import _relative, description as auth_description
from .consent_forms import REFUSALS, consent_forms_refusal
from .descriptions import CONNECTORS, DescriptionError, check_rules, check_schema
from .typescript import HEADER, _auth, js, js_block

CASES = CONNECTORS / "_cases" / "consent.yaml"
OUTPUT_NAME = "consent-cases.ts"
CONNECTOR = "consent_cases"

_TEXTS = {"type": "object", "minProperties": 1, "additionalProperties": {"type": "string"}}
_NAME = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"}
_TEXT_OR_NULL = {"type": ["string", "null"]}


def _closed(properties: dict, optional: tuple[str, ...] = ()) -> dict:
    return {"type": "object", "additionalProperties": False, "properties": properties,
            "required": [key for key in properties if key not in optional]}


_REQUEST = {"headers": {**_TEXTS, "propertyNames": {"pattern": "^[a-z0-9-]+$"}}, "body": _TEXTS}
_CONSENTED = {"oneOf": [{"type": "null"}, _closed({"who": {"type": "string"}, "workspace": _TEXT_OR_NULL, "subject": _TEXT_OR_NULL})]}
SCHEMA = _closed({
    "cases": {"type": "array", "minItems": 1, "items": _closed({
        "name": _NAME, "auth": {"type": "object"}, "scope": _TEXT_OR_NULL, "exchange": _closed(_REQUEST), "renew": _closed(_REQUEST),
        "answer": {"type": "object"}, "granted": {"type": ["array", "null"], "items": {"type": "string"}},
        "introspect": _closed({**_REQUEST, "answers": {"type": "array", "minItems": 1, "items": _closed({"answer": {"type": "object"}, "consented": _CONSENTED})}}),
        "revoke": _closed(_REQUEST),
    }, ("introspect", "revoke"))},
    "refused": {"type": "array", "minItems": 1, "items": _closed({
        "name": _NAME, "base": _NAME, "changes": {"type": "object", "minProperties": 1}, "code": {"enum": list(REFUSALS)}, "host": {"type": "boolean"}})},
    "requirements": {"type": "array", "minItems": 1, "items": _closed({
        "name": _NAME, "requires": {"type": "array", "minItems": 1}, "answer": {"type": "object"}, "met": {"type": "boolean"}})},
    "accesses": {"type": "array", "minItems": 1, "items": _closed({
        "name": _NAME, "declared": {"type": "array", "minItems": 2, "items": _closed({"name": _NAME, "original": {"const": True}}, ("original",))},
        "retained": _TEXT_OR_NULL, "opens": _TEXT_OR_NULL})},
})


@dataclass(frozen=True)
class ConsentCases:
    path: pathlib.Path
    cases: list[dict]
    refused: list[dict]
    requirements: list[dict]
    accesses: list[dict]


def description(auth: dict) -> dict:
    """La description minimale qui porte cet `auth` : un consentement, et sa lecture `get_me`, sans argument."""
    described = auth_description({"auth": auth, "credential": []})
    described["connector"] = {key: value for key, value in described["connector"].items() if key != "credential"} | {
        "name": CONNECTOR, "namespace": CONNECTOR, "modes": ["byo_user"]}
    described["functions"] = [{
        "name": "get_me", "class": "read", "description": "Who the account acts as.",
        "input": {"type": "object", "additionalProperties": False, "properties": {}},
        "examples": [{"title": "Me", "input": {}}], "call": {"method": "GET", "path": "/me"}}]
    return described


def refused_auth(loaded: dict, refused: dict) -> dict:
    """L'`auth` du cas de base, ses clés changées ; `null` retire la clé."""
    auth = copy.deepcopy(next(case["auth"] for case in loaded["cases"] if case["name"] == refused["base"]))
    return {key: value for key, value in {**auth, **refused["changes"]}.items() if value is not None}


def load(path: pathlib.Path = CASES) -> ConsentCases:
    """Le fichier lu, sa forme contrôlée, chaque `auth` jugé comme celui d'une description, chaque refus par son code."""
    where = _relative(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    error = next(iter(sorted(Draft202012Validator(SCHEMA).iter_errors(data), key=lambda e: list(map(str, e.absolute_path)))), None)
    if error is not None:
        at = "/".join(str(p) for p in error.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the consent cases form at {at}: {error.message}")
    for group in ("cases", "refused", "requirements", "accesses"):
        names = [case["name"] for case in data[group]]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise DescriptionError(f"{where}: {group}: name(s) declared twice: {', '.join(twice)}")
    for case in data["cases"]:
        checked = description(case["auth"])
        check_schema(checked, f"{where}: case {case['name']}")
        check_rules(checked, f"{where}: case {case['name']}")
        for part, declared in (("revoke", "revoke" in case["auth"]), ("introspect", "introspect" in case["auth"]["identity"])):
            if (part in case) != declared:
                raise DescriptionError(f"{where}: case {case['name']}: {part} is given exactly when its auth declares it")
    for refused in data["refused"]:
        at = f"{where}: refused {refused['name']}"
        checked = description(refused_auth(data, refused))
        check_schema(checked, at)
        found = consent_forms_refusal(checked["connector"])
        if found is None or found[0] != refused["code"]:
            raise DescriptionError(f"{at}: rule 44 says {found and found[0]!r}, not {refused['code']!r}")
    for required in data["requirements"]:
        auth = copy.deepcopy(data["cases"][0]["auth"])
        auth["identity"]["requires"] = required["requires"]
        check_schema(description(auth), f"{where}: requirements {required['name']}")
    return ConsentCases(path=path, cases=data["cases"], refused=[{**r, "auth": refused_auth(data, r)} for r in data["refused"]], requirements=data["requirements"],
                        accesses=data["accesses"])


TYPES = '''
/** A request to the provider: its headers (names in lowercase, `accept` left out) and its body, a form or JSON as `content-type` says. */
export type ConsentRequest = { readonly headers: { readonly [header: string]: string }; readonly body: { readonly [param: string]: string } }

/**
 * A common case of a consent (connectors/_cases/consent.yaml): the auth, the scope sent in the authorization address (null:
 * none), the requests of the code exchange and of a renewal, the token answer and the scopes read from it, the
 * introspection with who each answer says consented (null: refused), and the withdrawal.
 */
export type ConsentCase = {
  readonly name: string
  readonly auth: OAuthUser
  readonly scope: string | null
  readonly exchange: ConsentRequest
  readonly renew: ConsentRequest
  readonly answer: { readonly [key: string]: unknown }
  readonly granted: readonly string[] | null
  readonly introspect?: ConsentRequest & {
    readonly answers: readonly { readonly answer: { readonly [key: string]: unknown }; readonly consented: { readonly who: string; readonly workspace: string | null; readonly subject: string | null } | null }[]
  }
  readonly revoke?: ConsentRequest
}

/** An auth that rule 44 refuses, and its code; `host`: whether the host refuses it too. */
export type RefusedConsent = { readonly name: string; readonly code: string; readonly host: boolean; readonly auth: unknown }

/** What an identity answer must say (`identity.requires`), however it is read; `met` false: the connection is refused, nothing is stored. */
export type RequirementCase = { readonly name: string; readonly requires: readonly IdentityRequirement[]; readonly answer: { readonly [key: string]: unknown }; readonly met: boolean }

/** The access an account opens by: `retained`, the one it kept (null: none); `opens` null: it is refused. */
export type AccessCase = { readonly name: string; readonly declared: readonly { readonly name: string; readonly original?: true }[]; readonly retained: string | null; readonly opens: string | null }

/** What every case is played with. */
export const consentInputs = {
  clientId: "client-not-real",
  clientSecret: "secret-not-real",
  code: "code-not-real",
  redirectUri: "https://host.example.test/callback",
  verifier: "verifier-not-real",
  refreshToken: "refresh-not-real",
  accessToken: "access-not-real",
} as const
'''


def _entry(pairs: list[tuple[str, str]]) -> str:
    return "  {\n" + "\n".join(f"    {key}: {value}," for key, value in pairs) + "\n  }"


def _case_source(case: dict) -> str:
    return _entry([(key, _auth(CONNECTOR, value) if key == "auth" else js_block(value, 2) if isinstance(value, dict) else js(value))
                   for key, value in case.items()])


def typescript_source(loaded: ConsentCases) -> str:
    """`ts/src/consent-cases.ts` : les types, puis les quatre listes."""
    refused = [_entry([("name", js(r["name"])), ("code", js(r["code"])), ("host", js(r["host"])), ("auth", _auth(CONNECTOR, r["auth"]))])
               for r in loaded.refused]
    groups = (("The common cases of a consent, in the order of the file.", "consentCases", "ConsentCase", [_case_source(c) for c in loaded.cases]),
              ("What rule 44 refuses.", "refusedConsents", "RefusedConsent", refused),
              ("What an identity answer must say.", "requirementCases", "RequirementCase", ["  " + js(r) for r in loaded.requirements]),
              ("The access an account opens by.", "accessCases", "AccessCase", ["  " + js(a) for a in loaded.accesses]))
    lists = "".join(f"\n/** {said} */\nexport const {name}: readonly {kind}[] = [\n" + ",\n".join(rows) + ",\n]\n" for said, name, kind, rows in groups)
    return HEADER.format(source=_relative(loaded.path)) + '\nimport type { IdentityRequirement, OAuthUser } from "./types"\n' + TYPES + lists
