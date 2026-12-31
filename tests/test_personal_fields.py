"""Chaque argument qui peut porter un texte libre ou désigner une personne est déclaré : `personal: true` dans la
description, ou inscrit à `tests/fixtures/non_personal_arguments.yaml` avec la raison qui le laisse visible.

L'essai entier porte sur les connecteurs que ce fichier nomme ; `DECLARED` tient les autres déjà relus. Est jugé, à toute profondeur de l'entrée d'une fonction :
- tout argument dont la forme n'est pas fermée : un texte sans liste de valeurs, sans format technique et sans motif
  qui exclut un nom, une adresse, un numéro et un lien ; un objet aux clés libres ;
- tout argument dont le nom dit une personne (naissance, sexe, téléphone), même fermé.
- tout curseur ou jeton de page, que rien n'exempte.
La marque d'un objet ou d'une liste couvre ce qu'il contient. Une exemption qui ne sert plus est refusée.
"""
from __future__ import annotations

import copy
import re
from fnmatch import fnmatchcase
from pathlib import Path

import pytest
import yaml

from fabrique.descriptions import CONNECTORS, check

EXEMPTIONS = yaml.safe_load(
    (Path(__file__).parent / "fixtures" / "non_personal_arguments.yaml").read_text(encoding="utf-8"))

COMBINATORS = ("anyOf", "oneOf", "allOf")
#: Un format qui nomme une valeur technique : une date, un identifiant, un montant.
CLOSED_FORMATS = {"uuid", "date", "date-time", "decimal"}
#: Ce qu'un motif doit refuser pour fermer un texte : un nom, une adresse, un numéro, un lien, l'identifiant d'un membre.
FREE_TEXTS = ("Claire Martin", "Martin", "claire.martin@example.com", "+33639985678", "12 rue des Lilas", "claire-martin",
              "https://www.example.com/claire-martin", "ACoAAB1x2y3", '"Claire Martin"')
#: Un argument qui dit une personne sous une forme fermée : une date de naissance, un sexe en liste de valeurs.
PERSON = re.compile(r"(^|_)(birth|birthday|gender|sex|phone|mobile)(_|$)")


#: Un curseur, un jeton de page : ce qu'il porte ne se lit pas, et ne sert à rien au journal.
CURSOR = {"cursor", "after", "page_token"}


def _closed(schema: dict) -> bool:
    if "enum" in schema or "const" in schema or schema.get("format") in CLOSED_FORMATS:
        return True
    types = schema.get("type")
    types = {types} if isinstance(types, str) else set(types or ())
    if types and not types & {"string", "object", "array"}:
        return True
    pattern = schema.get("pattern")
    return types <= {"string", "null"} and pattern is not None and not any(re.search(pattern, text) for text in FREE_TEXTS)


def _undeclared(schema: dict, path: str = "", branch: bool = False) -> set[str]:
    """Le chemin de chaque argument à déclarer et sans marque : `a.b` dans un objet, `a[].b` dans les éléments d'une
    liste, `a.*` pour les clés libres. Une branche sans type (`anyOf: [{required: [a]}]`) ne dit rien de neuf."""
    if schema.get("personal") is True:
        return set()
    assert "$ref" not in schema and "prefixItems" not in schema, f"{path}: forme que cet essai ne lit pas"
    found: set[str] = set()
    inner = False
    for name, child in (schema.get("properties") or {}).items():
        inner = True
        if isinstance(child, dict):
            found |= _undeclared(child, f"{path}.{name}" if path else name, branch)
    if isinstance(schema.get("items"), dict):
        inner = True
        found |= _undeclared(schema["items"], f"{path}[]", branch)
    if isinstance(schema.get("additionalProperties"), dict):
        inner = True
        found |= _undeclared(schema["additionalProperties"], f"{path}.*", branch)
    for key in COMBINATORS:
        for child in schema.get(key) or []:
            inner = inner or "type" in child or "enum" in child or "const" in child
            found |= _undeclared(child, path, True)
    if not path or (branch and "type" not in schema):
        return found
    strict_object = schema.get("type") == "object" and schema.get("additionalProperties") is False
    named = PERSON.search(path.rsplit(".", 1)[-1].removesuffix("[]")) and schema.get("type") != "boolean"
    if named or not (inner or strict_object or _closed(schema)):
        found.add(path)
    return found


def _functions(connector: str) -> list[dict]:
    path = CONNECTORS / connector / "connector.yaml"
    description = yaml.safe_load(path.read_text(encoding="utf-8"))
    check(description, path)
    return description["functions"]


def _exempted(entry: dict, function: str, argument: str) -> bool:
    return argument in entry["arguments"] and any(fnmatchcase(function, name) for name in entry.get("functions", ["*"]))


@pytest.mark.parametrize("connector", sorted(EXEMPTIONS))
def test_every_free_text_or_person_is_marked_or_exempted_with_a_reason(connector):
    entries = EXEMPTIONS[connector]
    missing = [f"{function['name']}: {argument}" for function in _functions(connector)
               for argument in sorted(_undeclared(function["input"]))
               if not any(_exempted(entry, function["name"], argument) for entry in entries)]
    assert not missing, (f"{connector} : ni `personal: true`, ni exemption motivée dans "
                         "tests/fixtures/non_personal_arguments.yaml :\n" + "\n".join(missing))


@pytest.mark.parametrize("connector", sorted(EXEMPTIONS))
def test_an_exemption_has_a_reason_and_still_serves(connector):
    undeclared = {(function["name"], argument) for function in _functions(connector)
                  for argument in _undeclared(function["input"])}
    for entry in EXEMPTIONS[connector]:
        assert set(entry) <= {"reason", "arguments", "functions"} and entry["reason"].strip(), entry
        assert not CURSOR & {argument.rsplit(".", 1)[-1] for argument in entry["arguments"]}, f"{connector} : curseur exempté"
        for argument in entry["arguments"]:
            for name in entry.get("functions", ["*"]):
                assert any(argument == at and fnmatchcase(function, name) for function, at in undeclared), (
                    f"{connector} : exemption sans objet, {name} {argument}")


@pytest.mark.parametrize("connector", sorted({*EXEMPTIONS, "gmail", "google_calendar", "google_drive", "google_drive_files"}))
def test_a_cursor_is_personal(connector):
    for function in _functions(connector):
        pagination = function.get("pagination") or {}
        cursors = CURSOR | ({pagination["request_param"]} if pagination.get("kind") == "cursor" else set())
        visible = {name for name, schema in (function["input"].get("properties") or {}).items()
                   if name in cursors and schema.get("personal") is not True}
        assert not visible, f"{connector}.{function['name']} : curseur visible, {sorted(visible)}"


def _without_marks(node):
    if isinstance(node, dict):
        return {key: _without_marks(value) for key, value in node.items() if not (key == "personal" and value is True)}
    return [_without_marks(item) for item in node] if isinstance(node, list) else node


@pytest.mark.parametrize("connector", sorted(EXEMPTIONS))
def test_a_removed_mark_is_seen(connector):
    """Sans ses marques, chaque fonction marquée manque à l'essai : la garde ne passe pas à vide."""
    functions = _functions(connector)
    marked = [f for f in functions if _without_marks(copy.deepcopy(f["input"])) != f["input"]]
    assert marked
    for function in marked:
        assert _undeclared(_without_marks(function["input"])) - _undeclared(function["input"]), function["name"]


#: Les connecteurs que la liste des exemptions ne couvre pas encore : ce qui y dit une personne, ou porte un texte écrit
#: pour elle, se nomme ici (`fnmatch`, `[` et `]` lus tels quels).
DECLARED = {
    "brevo": ("html_content", "subject", "preview_text", "headers.*", "to_field", "ext_id", "deal_name", "payload.name",
              "fields.htmlContent", "fields.subject", "fields.previewText"),
    "dataforseo": ("user_prompt",),
    "heyreach": ("message", "subject", "leads[].position", "leads[].companyName"),
    "hubspot": ("custom_properties.*", "filter_groups[].filters[].value", "filter_groups[].filters[].highValue",
                "filter_branch"),
    "instantly": ("html", "text", "subject", "sequences[].steps[].variants[].body",
                  "sequences[].steps[].variants[].subject", "company_name", "job_title", "leads[].job_title", "search"),
    "klaviyo": ("data.attributes.email", "data.attributes.phone_number", "data.attributes.first_name",
                "data.attributes.last_name", "data.attributes.location.*", "data.attributes.properties",
                "data.attributes.profile.*", "data.attributes.profiles.*", "filter", "profile_id"),
    "lemlist": ("message", "content", "subject", "note", "title", "custom_fields", "search", "contact.*", "lead.*",
                "data.message", "data.altMessage", "data.content", "data.subject", "step.message", "step.altMessage",
                "step.subject", "filters[].in[]", "filters[].out[]"),
    "linear": ("body", "description", "title", "name"),
    "metricool": ("text", "first_comment_text", "media[]", "media_alt_text[]", "*.title"),
    "notion": ("children[]", "properties", "query", "text", "title[]", "insert_content.content",
               "replace_content.new_str", "update_content.*"),
    "qonto": ("email", "name", "query", "iban", "iban[]", "ibans[]", "tax_identification_number", "vat_number"),
}


@pytest.mark.parametrize("connector", sorted(DECLARED))
def test_the_declared_arguments_stay_marked(connector):
    inputs = [function["input"] for function in _functions(connector)]
    visible = {argument for schema in inputs for argument in _undeclared(schema)}
    known = {argument for schema in inputs for argument in _undeclared(_without_marks(schema))}
    for name in DECLARED[connector]:
        pattern = name.replace("[", "[[]")
        assert any(fnmatchcase(argument, pattern) for argument in known), f"{connector} : {name} n'existe pas"
        left = sorted(argument for argument in visible if fnmatchcase(argument, pattern))
        assert not left, f"{connector} : sans marque, {left}"


#: L'adresse où un service envoie ses événements vaut souvent un secret : qui la connaît peut y poster.
CALLED_BACK = {"webhook_url", "target_url", "target_hook_url", "notify_url", "secret"}


@pytest.mark.parametrize("connector", sorted(path.parent.name for path in CONNECTORS.glob("[!_]*/connector.yaml")))
def test_an_address_that_receives_events_is_marked(connector):
    left = [f"{function['name']}: {argument}" for function in _functions(connector)
            for argument in sorted(_undeclared(function["input"]))
            if (name := argument.rsplit(".", 1)[-1]) in CALLED_BACK or (name == "url" and "webhook" in function["name"])]
    assert not left, f"{connector} : sans marque, {left}"
