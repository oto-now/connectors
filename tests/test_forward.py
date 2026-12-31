"""Transférer un message (`call.message.forward`, règle 42) : les cas communs, relus par le paquet `email` de Python, la sortie
TypeScript, et la sortie Python, où une fonction qui transfère n'est jamais servie."""
from __future__ import annotations

import base64
import copy
import email
import email.policy

import pytest

from fabrique import carte, forward_cases as cases
from fabrique.build import generate
from fabrique.descriptions import CONNECTORS, Description, DescriptionError, check_rules, load, load_all
from fabrique.forward import typescript_only
from fabrique.python import declared
from fabrique.served import served
from fabrique.typescript import function_definition
from oto.connectors import descriptions
from oto.connectors.declared import DECLARED

LOADED = cases.load()
DATA = LOADED.description.data
SENT = [case for case in LOADED.cases if "message" in case]


def _header(case: dict, name: str) -> str:
    return next(h["value"] for h in case["original"]["payload"]["headers"] if h["name"] == name)


@pytest.mark.parametrize("case", SENT, ids=[case["name"] for case in SENT])
def test_the_message_expected_carries_the_original_and_none_of_its_recipients(case):
    raw = "".join(f"{line}\r\n" for line in case["message"]).encode()
    read = email.message_from_bytes(raw, policy=email.policy.default)
    assert not read.defects
    assert [a.addr_spec for a in read["To"].addresses] == case["input"]["to"]
    assert not any(read[name] for name in ("Bcc", "Reply-To", "In-Reply-To", "References"))
    assert read["Subject"] == case["input"].get("subject", f"Fwd: {_header(case, 'Subject')}")
    for kind in ("plain", "html") if "html" in case["input"] else ("plain",):
        text = read.get_body((kind,)).get_content()
        assert _header(case, "Subject") in text and "hidden@example.test" not in text and "<style" not in text
        original = next(p for p in case["original"]["payload"]["parts"] if p["mimeType"] == f"text/{kind}")["body"]["data"]
        last = base64.urlsafe_b64decode(original + "==").decode().split("</style>")[-1]
        assert last.strip() in text.replace("\r\n", "\n")
    assert [part.get_content().decode() for part in read.iter_attachments()] == list(case["files"].values())


def test_a_refused_function_is_refused_by_its_code_and_the_good_one_is_not():
    check_rules(DATA, "forward")
    for refused in LOADED.refused:
        with pytest.raises(DescriptionError, match=f"rule 42.*{refused['refusal']}"):
            check_rules(cases.with_refused(DATA, refused), "forward")


@pytest.mark.parametrize("given", [{"send": {"kind": "mail"}}, {"sends": True}])
def test_a_function_that_counts_as_a_send_never_forwards(given):
    changed = copy.deepcopy(DATA)
    function = next(f for f in changed["functions"] if f["name"] == "forward_draft")
    function.update(given)
    assert cases.forward_refusal(function, changed["functions"])[0] == "message_forward_sends"


def test_typescript_qualifies_the_two_reads():
    source = function_definition("x", next(f for f in DATA["functions"] if f["name"] == "forward_draft"))
    assert '"forward": {"message": {"function": "x.get_message"' in source
    assert '"files": {"function": "x.get_attachment"' in source


def test_no_python_output_serves_a_function_that_forwards_whatever_its_connector():
    description = Description(path=LOADED.description.path, data=copy.deepcopy(DATA))
    for function in description.data["functions"]:
        function["cost"] = {"per": "request"}
    names = {f["name"] for f in DATA["functions"]}
    assert {f["name"] for f in served(description)["functions"]} == names - {"forward_draft"}
    assert set(declared([description])["forward_cases"]) == names - {"forward_draft"}
    for one in load_all():
        for function in filter(typescript_only, one.data["functions"]):
            assert function["name"] not in {f["name"] for f in descriptions.load(one.name)["functions"]}
            assert function["name"] not in DECLARED.get(one.name, {})


def test_the_map_names_what_only_typescript_serves():
    section = generate().carte.split("## Servies en TypeScript seulement")[1]
    named = [line[3:-1] for line in section.splitlines() if line.startswith("- `")]
    assert named == carte.typescript_names(load_all()) and "gmail.create_forward_draft" in named


def test_gmail_forwards_in_a_draft_and_marks_what_it_is_given_as_personal():
    function = next(f for f in load(CONNECTORS / "gmail" / "connector.yaml").data["functions"] if f["name"] == "create_forward_draft")
    assert typescript_only(function) and function["class"] == "write"
    properties = function["input"]["properties"]
    assert {name for name, schema in properties.items() if schema.get("personal")} == {"to", "cc", "bcc", "subject", "text", "html"}
