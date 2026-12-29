"""L'encodage de repli d'un texte rendu en fichier (`output.file.fallback_encoding`) : cas communs, exécution, règle 17."""
from __future__ import annotations

import copy
import json

import pytest

import files_fake
from fabrique import text_encoding_cases
from fabrique.descriptions import DescriptionError, check_output_file, output_file, schema
from oto.connectors import files
from oto.connectors.files import FileOutputError, file_output
from oto.connectors.rules.text_encoding import as_utf8

DATA = json.loads(text_encoding_cases.CASES.read_text(encoding="utf-8"))
CASES = [pytest.param(case, id=case["name"]) for case in DATA["cases"]]
FILE = {"from": "body", "types": {"txt": ["text/plain"]}, "name": {"template": "a.txt"}, "max_bytes": 4096,
        "fallback_encoding": "windows-1252"}
SIEGE = b"Si\xe8ge"


def _rendered(monkeypatch, body: bytes, **change) -> bytes:
    file = {key: value for key, value in {**FILE, **change}.items() if value is not None}
    monkeypatch.setattr(files, "DECLARED", {"demo": {"get_text": {"file": file, "timeout_s": 30}}})
    answer = files_fake.answer({"status": 200, "headers": {"Content-Type": "text/plain"}, "bytes": body})
    return file_output("demo", "get_text", answer=answer, args={}, session=files_fake.session(files_fake.FakeTransport(None)),
                       base_url="https://api.example.test").content


@pytest.mark.parametrize("case", CASES)
def test_the_common_cases(case):
    kept = as_utf8(bytes.fromhex(case["given"]), case["maxBytes"])
    assert (None if kept is None else kept.hex()) == case["kept"]


@pytest.mark.parametrize("case", [case for case in CASES if case.values[0]["given"]])
def test_the_common_cases_through_the_file(monkeypatch, case):
    given = bytes.fromhex(case["given"])
    if case["kept"] is None:
        with pytest.raises(FileOutputError) as raised:
            _rendered(monkeypatch, given, max_bytes=case["maxBytes"])
        assert raised.value.code == "file_too_large"
    else:
        assert _rendered(monkeypatch, given, max_bytes=case["maxBytes"]).hex() == case["kept"]


def test_without_the_fallback_the_bytes_are_kept_as_received(monkeypatch):
    assert _rendered(monkeypatch, SIEGE, fallback_encoding=None) == SIEGE
    assert _rendered(monkeypatch, SIEGE).decode("utf-8") == "Siège"


def test_the_limit_holds_on_what_is_received_too(monkeypatch):
    with pytest.raises(FileOutputError) as raised:
        _rendered(monkeypatch, SIEGE, max_bytes=4)
    assert raised.value.code == "file_too_large"


def test_a_case_read_otherwise_stops_the_fabrique(tmp_path):
    data = copy.deepcopy(DATA)
    data["cases"][1]["kept"] = "00"
    path = tmp_path / "text_encoding.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(DescriptionError, match="reads it otherwise"):
        text_encoding_cases.load(path)


def _check(**change) -> None:
    function = {"name": "get_text", "input": {"properties": {}}, "output": {"file": {**FILE, **change}}}
    check_output_file({"connector": {}, "functions": [function]}, function, "demo")


def test_the_rule_admits_texts_and_both_outputs_say_the_encoding():
    assert schema()["$defs"]["output_file"]["properties"]["fallback_encoding"]["enum"] == ["windows-1252"]
    _check()
    _check(types={"csv": ["text/csv"], "md": ["text/markdown"]}, name={"template": "a.md"})
    resolved = output_file({"output": {"file": FILE}})
    assert resolved["fallback_encoding"] == "windows-1252"
    assert "fallback_encoding" not in output_file({"output": {"file": {k: v for k, v in FILE.items() if k != "fallback_encoding"}}})


@pytest.mark.parametrize("change, said", [
    ({"from": "text"}, "only for from: body"),
    ({"from": "url", "path": "url"}, "only for from: body"),
    ({"types": {"txt": ["text/plain"], "pdf": ["application/pdf"]}}, r"only for text \(txt, csv, md\), not pdf"),
    ({"types": {"json": ["application/json"]}, "name": {"template": "a.json"}}, "not json"),
    ({"fallback_encoding": "iso-8859-15"}, "fallback_encoding is windows-1252"),
], ids=str)
def test_the_rule_refuses_the_rest(change, said):
    with pytest.raises(DescriptionError, match=said):
        _check(**change)
