"""Les cas communs du message construit (`connectors/_cases/message.yaml`), côté Python, une ligne par cas.

Le moteur de la lib n'exécute pas `call.message` : il refuse la fonction avant tout envoi (`Unsupported`). Les cas se
vérifient ici contre une référence bâtie à côté du moteur : le message composé selon docs/conception/corps-de-requete.md
(« Un message construit »), sous les frontières du cas, et la requête que le moteur envoie pour la même fonction sans
`message`, le message posé en base64url à `at`. Chaque message attendu est relu aussi par le paquet `email` de Python, un
lecteur qui ne doit rien à la référence : en-têtes décodés, texte, HTML, noms et octets des pièces jointes. Le paquet de
l'hôte joue les mêmes cas, sortis par la fabrique dans `ts/src/message-cases.ts`, contre son moteur. Les fonctions
refusées le sont par la fabrique (règle 31), avec leur code.
"""
from __future__ import annotations

import base64
import copy
import email
import email.policy
import re
import string

import pytest
from jsonschema import Draft202012Validator

import engine_fake
from fabrique import message_cases
from fabrique.descriptions import DescriptionError, check_rules
from fabrique.message import MESSAGE_REFUSALS, message_refusal
from oto.connectors import engine

LOADED = message_cases.load()
FUNCTIONS = {function["name"]: function for function in LOADED.description.data["functions"]}
WHERE = "connectors/_cases/message.yaml"

# --- La référence ----------------------------------------------------------------------------------------------------
FOLD = "\r\n "
# Les octets UTF-8 d'un mot encodé (RFC 2047) : 45 octets donnent 60 caractères de base64, 72 avec `=?UTF-8?B?` et `?=`,
# sous les 75 de la RFC.
WORD_BYTES = 45
LINE = 76
SEGMENT = 60
ATTR_CHAR = set(string.ascii_letters + string.digits + "!#$&+-.^_`|~")
HEADERS = (("to", "To"), ("cc", "Cc"), ("bcc", "Bcc"), ("subject", "Subject"), ("in_reply_to", "In-Reply-To"),
           ("references", "References"))


def _printable(text: str) -> bool:
    return all(" " <= char <= "~" for char in text)


def _control(text: str) -> bool:
    return any(ord(char) < 0x20 or ord(char) == 0x7F for char in text)


def encoded_words(text: str) -> str:
    """Le texte en mots encodés `=?UTF-8?B?…?=`, chacun d'au plus 45 octets de caractères entiers, joints par CRLF
    espace."""
    words, chunk = [], b""
    for char in text:
        octets = char.encode("utf-8")
        if chunk and len(chunk) + len(octets) > WORD_BYTES:
            words.append(chunk)
            chunk = b""
        chunk += octets
    words.append(chunk)
    return FOLD.join(f"=?UTF-8?B?{base64.b64encode(word).decode('ascii')}?=" for word in words)


# Les caractères spéciaux de la RFC 5322 (§ 3.2.3) : un nom qui en porte un s'écrit entre guillemets.
SPECIALS = set('()<>[]:;@\\,."')
# Ce qu'une addr-spec ne porte jamais ici : un blanc, ou ce qui ferait d'une entrée deux adresses.
NOT_IN_ADDRESS = set(' ,;<>"')
QUOTED = re.compile(r'^"(?:[^"\\]|\\.)*"$')


def split_address(item: str) -> tuple[str | None, str]:
    """Le nom (`None` sans `<…>` final) et l'addr-spec d'une entrée, espaces de bout retirés."""
    text = item.strip(" ")
    if text.endswith(">") and "<" in text:
        cut = text.rindex("<")
        return text[:cut].strip(" "), text[cut + 1:-1]
    return None, text


def address_refused(item: str) -> bool:
    """L'addr-spec porte un blanc, `,`, `;`, `<`, `>` ou `"` : l'entrée ferait plus d'un destinataire."""
    return any(char in NOT_IN_ADDRESS for char in split_address(item)[1])


def address(item: str) -> str:
    """Une adresse, un seul destinataire : son nom en mots encodés quand il n'est pas fait de U+0020 à U+007E, entre
    guillemets (`\\` et `"` échappés) quand il porte un caractère spécial sans être déjà cité, sinon tel quel."""
    name, mailbox = split_address(item)
    if name is None:
        return mailbox
    if not _printable(name):
        if len(name) >= 2 and name[0] == name[-1] == '"':
            name = name[1:-1]
        return f"{encoded_words(name)} <{mailbox}>"
    if not QUOTED.match(name) and any(char in SPECIALS for char in name):
        name = '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"{name} <{mailbox}>" if name else f"<{mailbox}>"


def header_value(field: str, value: object) -> str:
    if field in ("to", "cc", "bcc"):
        return ("," + FOLD).join(address(item) for item in value)
    if field == "subject":
        return value if _printable(value) else encoded_words(value)
    return FOLD.join(token for token in value.split(" ") if token)


def base64_lines(octets: bytes) -> list[str]:
    text = base64.b64encode(octets).decode("ascii")
    return [text[i:i + LINE] for i in range(0, len(text), LINE)]


def disposition(name: str) -> list[str]:
    """`Content-Disposition` d'une pièce jointe : le nom entre guillemets, ou en RFC 2231, coupé au-delà de 60
    caractères, jamais au milieu d'un caractère."""
    if _printable(name) and '"' not in name and "\\" not in name:
        return [f'Content-Disposition: attachment; filename="{name}"']
    tokens = [char if char in ATTR_CHAR else "".join(f"%{b:02X}" for b in char.encode("utf-8")) for char in name]
    segments = [""]
    for token in tokens:
        if len(segments[-1]) + len(token) > SEGMENT:
            segments.append("")
        segments[-1] += token
    if len(segments) == 1:
        return [f"Content-Disposition: attachment; filename*=UTF-8''{segments[0]}"]
    last = len(segments) - 1
    return ["Content-Disposition: attachment;"] + [
        f" filename*{i}*={'UTF-8' + chr(39) * 2 if i == 0 else ''}{segment}{';' if i < last else ''}"
        for i, segment in enumerate(segments)]


def _text_part(subtype: str, text: str) -> tuple[list[str], list[str]]:
    return ([f"Content-Type: text/{subtype}; charset=UTF-8", "Content-Transfer-Encoding: base64"],
            base64_lines(text.encode("utf-8")))


def _multipart(subtype: str, boundary: str, parts: list[tuple[list[str], list[str]]]) -> tuple[list[str], list[str]]:
    content: list[str] = []
    for headers, lines in parts:
        content += [f"--{boundary}", *headers, "", *lines]
    return [f'Content-Type: multipart/{subtype}; boundary="{boundary}"'], content + [f"--{boundary}--"]


def render(fields: dict, files: list[dict], boundaries: list[str]) -> list[str]:
    """Les lignes du message : champ → valeur donnée (un champ absent, une liste vide, n'écrivent rien), les fichiers
    joints du magasin, les frontières, la plus extérieure d'abord."""
    lines: list[str] = []
    for field, name in HEADERS:
        if fields.get(field) is not None:
            lines += f"{name}: {header_value(field, fields[field])}".split("\r\n")
    lines.append("MIME-Version: 1.0")
    queue = list(boundaries)
    text, html = fields.get("text"), fields.get("html")
    if files:
        mixed = queue.pop(0)
    if text is not None and html is not None:
        body = _multipart("alternative", queue.pop(0), [_text_part("plain", text), _text_part("html", html)])
    else:
        body = _text_part("html", html) if html is not None else _text_part("plain", text or "")
    if files:
        attached = [([f"Content-Type: {stored['type']}", *disposition(stored["name"]), "Content-Transfer-Encoding: base64"],
                     base64_lines(stored["text"].encode("utf-8"))) for stored in files]
        body = _multipart("mixed", mixed, [body, *attached])
    assert not queue, "one boundary per multipart"
    headers, content = body
    return lines + headers + [""] + content


def _set(body: dict, at: str, value: str) -> dict:
    node = body
    keys = at.split(".")
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value
    return body


def reference(description: dict, function: dict, given: dict, store: dict, boundaries: list[str]) -> dict:
    """Ce que doit faire l'hôte, par référence : le refus de l'appel, ou le message et la requête que le moteur envoie
    pour la même fonction sans `message`, le message posé en base64url à `at`, avec les fichiers consommés."""
    message = function["call"]["message"]
    fields = {field: message_cases.given(function, given, field) for field in message if field not in ("at", "max_bytes")}
    fields = {field: value for field, value in fields.items() if value is not None}
    for field, _name in HEADERS:
        values = fields.get(field)
        if values is not None and any(_control(v) for v in (values if isinstance(values, list) else [values])):
            return {"refusal": "message_header_control"}
    if any(address_refused(item) for field in ("to", "cc", "bcc") for item in fields.get(field) or []):
        return {"refusal": "message_address"}
    ids = fields.pop("attachments", [])
    if any(file_id not in store for file_id in ids):
        return {"refusal": "not_found"}
    files = [store[file_id] for file_id in ids]
    if sum(len(f["text"].encode("utf-8")) for f in files) > message.get("max_bytes", 4_194_304):
        return {"refusal": "file_too_large"}
    lines = render(fields, files, boundaries)
    plain = copy.deepcopy(function)
    del plain["call"]["message"]
    arguments = {key: value for key, value in given.items() if key not in message.values()}
    for argument in message.values():
        plain["input"]["properties"].pop(argument, None)
    vendor = engine_fake.Vendor(engine_fake.answer(200, {}))
    credential = {field["name"]: "test-key-not-real" for field in description["connector"].get("credential", [])}
    # Une connexion d'une personne (`oauth2_user`) signe avec le jeton que passe l'hôte, au niveau qui sert la fonction.
    consent = ({"token": "test-token-not-real", "access_level": "full"}
               if description["connector"]["auth"]["kind"] == "oauth2_user" else {})
    engine.call({**description, "functions": [plain]}, plain["name"], arguments, credential=credential,
                session=engine_fake.session(vendor), **consent)
    (request,) = vendor.requests
    sent = engine_fake.placed(engine_fake.sent(request, description["connector"]["base_url"]))
    sent["body"] = _set(sent["body"] or {}, message["at"], message_cases.raw(lines))
    consumed = [file_id for file_id in dict.fromkeys(ids) if not store[file_id].get("page")]
    return {"message": lines, "request": sent, "consumed": consumed}


# --- Les cas ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("case", LOADED.cases, ids=[case["name"] for case in LOADED.cases])
def test_message_case(case):
    function = case["function"]
    assert Draft202012Validator(function["input"]).is_valid(case["input"])
    got = reference(LOADED.description.data, function, case["input"], LOADED.files, case.get("boundaries", []))
    expected = ({"refusal": case["refusal"]} if "refusal" in case
                else {"message": case["message"], "request": case["request"], "consumed": case["consumed"]})
    assert got == expected


def _unquoted(name: str) -> str:
    """Le nom tel qu'un lecteur le rend : sans ses guillemets, ses échappements levés."""
    return re.sub(r"\\(.)", r"\1", name[1:-1]) if QUOTED.match(name) else name


@pytest.mark.parametrize("case", [case for case in LOADED.cases if "message" in case],
                         ids=[case["name"] for case in LOADED.cases if "message" in case])
def test_python_email_reads_the_message_back(case):
    """Le paquet `email` de Python relit chaque message : en-têtes décodés, texte, HTML, pièces jointes."""
    function = case["function"]
    parsed = email.message_from_bytes("".join(line + "\r\n" for line in case["message"]).encode("utf-8"),
                                      policy=email.policy.default)
    assert parsed.defects == [] and all(part.defects == [] for part in parsed.walk())
    value = lambda field: message_cases.given(function, case["input"], field)  # noqa: E731
    for field, name in HEADERS:
        if value(field) is None:
            assert name not in parsed
        elif field in ("to", "cc", "bcc"):
            names = [_unquoted(split_address(item)[0] or "") for item in value(field)]
            assert [a.display_name for a in parsed[name].addresses] == names
            assert [a.addr_spec for a in parsed[name].addresses] == [split_address(item)[1] for item in value(field)]
        elif field == "subject":
            assert parsed[name] == value(field)
        else:
            assert " ".join(str(parsed[name]).split()) == " ".join(value(field).split())
    for subtype in ("plain", "html"):
        given = value("text" if subtype == "plain" else "html")
        found = parsed.get_body(preferencelist=(subtype,))
        if given is not None:
            assert found.get_content_type() == f"text/{subtype}" and found.get_content() == given
    attachments = list(parsed.iter_attachments())
    ids = value("attachments") or []
    assert [part.get_filename() for part in attachments] == [LOADED.files[i]["name"] for i in ids]
    assert [part.get_payload(decode=True) for part in attachments] == [LOADED.files[i]["text"].encode() for i in ids]
    assert [part.get_content_type() for part in attachments] == [LOADED.files[i]["type"] for i in ids]


def test_no_line_of_a_message_is_longer_than_998_characters():
    assert max(len(line) for case in LOADED.cases for line in case.get("message", [])) <= 998


@pytest.mark.parametrize("function", LOADED.description.data["functions"], ids=list(FUNCTIONS))
def test_the_python_engine_refuses_the_function_before_anything_is_sent(function):
    case = next(case for case in LOADED.cases if case["function"]["name"] == function["name"])
    vendor = engine_fake.Vendor()
    with pytest.raises(engine.Unsupported, match=r"call\.message"):
        engine.call(LOADED.description.data, function["name"], case["input"], credential={"api_key": "test-key-not-real"},
                    session=engine_fake.session(vendor))
    assert vendor.requests == []


def test_every_call_refusal_has_a_case():
    assert {case["refusal"] for case in LOADED.cases if "refusal" in case} == set(message_cases.CALL_REFUSALS)


@pytest.mark.parametrize("rejected", LOADED.rejected, ids=[rejected["name"] for rejected in LOADED.rejected])
def test_rejected_input_is_refused_by_the_schema(rejected):
    assert not Draft202012Validator(FUNCTIONS[rejected["function"]]["input"]).is_valid(rejected["input"])


@pytest.mark.parametrize("refused", LOADED.refused, ids=[refused["name"] for refused in LOADED.refused])
def test_refused_function_is_refused_by_rule_31(refused):
    function = refused["function"]
    code, _reason = message_refusal(function)
    assert code == refused["refusal"]
    with pytest.raises(DescriptionError, match=re.escape(f"function {function['name']}: call.message: {code}: ")):
        check_rules(message_cases.alone(LOADED, function), WHERE)


def test_every_refusal_has_a_refused_function_in_order():
    assert MESSAGE_REFUSALS == ("message_body_form", "message_place", "message_method", "message_paginated",
                                "message_argument_type", "message_max_bytes")
    assert [refused["refusal"] for refused in LOADED.refused] == list(MESSAGE_REFUSALS)


# --- La règle 31, au détail ------------------------------------------------------------------------------------------

def _draft(change) -> dict:
    function = copy.deepcopy(FUNCTIONS["create_draft"])
    change(function)
    return function


@pytest.mark.parametrize("at, code", [
    ("message.raw", None), ("raw", None), ("envelope.message.raw", None), ("message", "message_place"),
    ("message.threadId", "message_place"), ("message.threadId.raw", "message_place"), ("kind", "message_place"),
    ("kind.raw", "message_place"),
], ids=["beside_an_entry", "at_the_root", "new_parents", "an_object_of_the_map", "an_entry", "under_an_entry",
        "a_constant", "under_a_constant"])
def test_the_place_of_the_message(at, code):
    function = _draft(lambda fn: fn["call"]["message"].update(at=at))
    assert (message_refusal(function) or (None,))[0] == code


@pytest.mark.parametrize("change", [
    lambda fn: fn["call"].update(body="thread_id"),
    lambda fn: fn["call"].update(body_list=True),
    lambda fn: fn["call"].update(inline_files={"thread_id": {"item": {"content": "{base64}"}}}),
], ids=["whole_body", "list_body", "inline_files"])
def test_a_body_form_the_rule_refuses(change):
    assert message_refusal(_draft(change))[0] == "message_body_form"


@pytest.mark.parametrize("argument, schema", [
    ("to", {"type": "string"}), ("cc", {"type": "array", "items": {"type": "integer"}}), ("subject", {"type": "array"}),
    ("text", {"type": "integer"}), ("attachments", {"type": "array", "items": {"type": "string"}}),
    ("attachments", {"type": "string"}),
], ids=["to_a_text", "cc_of_numbers", "subject_a_list", "text_a_number", "attachments_unbounded", "attachments_a_text"])
def test_an_argument_type_the_rule_refuses(argument, schema):
    function = _draft(lambda fn: fn["input"]["properties"].update({argument: schema}))
    assert message_refusal(function)[0] == "message_argument_type"


@pytest.mark.parametrize("max_bytes, code", [(1, None), (26214400, None), (0, "message_max_bytes"),
                                             (26214401, "message_max_bytes")])
def test_max_bytes_bounds(max_bytes, code):
    function = _draft(lambda fn: fn["call"]["message"].update(max_bytes=max_bytes))
    assert (message_refusal(function) or (None,))[0] == code


def test_max_bytes_goes_with_attachments():
    def change(fn):
        del fn["call"]["message"]["attachments"]
        del fn["input"]["properties"]["attachments"]
        del fn["examples"]
    assert message_refusal(_draft(change))[0] == "message_max_bytes"


def test_a_field_of_the_message_goes_nowhere_else():
    function = _draft(lambda fn: fn["call"].update(query={"q": "subject"}))
    with pytest.raises(DescriptionError, match=r"argument 'subject' goes to two places \(query 'q' and message 'subject'\)"):
        check_rules(message_cases.alone(LOADED, function), WHERE)


def test_a_field_of_the_message_is_never_encoded():
    function = _draft(lambda fn: fn["call"].update(encode={"subject": "json"}))
    with pytest.raises(DescriptionError, match="a field of a built message, is never encoded"):
        check_rules(message_cases.alone(LOADED, function), WHERE)


def test_typescript_carries_the_resolved_message():
    source = message_cases.typescript_source(LOADED)
    assert ('    message: {"at": "message.raw", "to": "to", "cc": "cc", "bcc": "bcc", "subject": "subject", '
            '"inReplyTo": "in_reply_to", "references": "references", "text": "text", "html": "html", '
            '"attachments": "attachments", "maxBytes": 48},\n') in source
    assert '    message: {"at": "raw", "to": "to", "subject": "subject", "text": "text"},\n' in source
    assert "export const messageRefusedFunctions: readonly MessageRefusedFunction[]" in source


# --- La référence, au détail -----------------------------------------------------------------------------------------

def test_an_encoded_word_never_cuts_a_character():
    words = encoded_words("é" * 30).split(FOLD)
    assert [len(base64.b64decode(word[10:-2])) for word in words] == [44, 16]
    assert all(len(word) <= 75 for word in words)


def test_a_quoted_name_loses_its_quotes_once_encoded():
    assert address(' "Zoé Martin" <zoe@example.test> ') == "=?UTF-8?B?Wm/DqSBNYXJ0aW4=?= <zoe@example.test>"
    assert address('"Martin, Zoe" <zoe@example.test>') == '"Martin, Zoe" <zoe@example.test>'


@pytest.mark.parametrize("item, written", [
    ("Martin, Zoe <zoe@example.test>", '"Martin, Zoe" <zoe@example.test>'),
    ('Jo "the boss" \\ Dupont <jo@example.test>', '"Jo \\"the boss\\" \\\\ Dupont" <jo@example.test>'),
    ("J. Doe <j@example.test>", '"J. Doe" <j@example.test>'),
    ("Jane Doe <jane@example.test>", "Jane Doe <jane@example.test>"),
    (" <jane@example.test> ", "<jane@example.test>"),
    ("jane@example.test", "jane@example.test"),
], ids=["comma", "quote_and_backslash", "dot", "plain", "no_name", "bare"])
def test_an_ascii_name_with_a_special_is_quoted(item, written):
    assert address(item) == written


@pytest.mark.parametrize("item", [
    "a@example.test, b@example.test", "a@example.test;b@example.test", "Jane <a@example.test, b@example.test>",
    "jane doe@example.test", 'Jane <"a"@example.test>', "a<b@example.test", "a@example.test>",
    "Jane <jane@example.test>, b@example.test",
], ids=["comma", "semicolon", "comma_inside", "blank", "quote", "lt", "gt", "a_second_address_after"])
def test_an_address_that_would_be_two_is_refused(item):
    assert address_refused(item)


def test_a_file_name_with_a_quote_goes_in_rfc_2231():
    assert disposition('say "hi".txt') == ["Content-Disposition: attachment; filename*=UTF-8''say%20%22hi%22.txt"]
