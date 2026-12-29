"""La connexion par session (`auth.kind: session_login`) : les cas communs, la règle 37 et l'exécution par le moteur Python.

Les cas communs (`connectors/_cases/session_login.json`) sont ceux que joue oto-core. Aucun réseau : chaque requête part vers
`engine_fake.Vendor`. Un mot de passe rejoué après un refus bloquerait le compte chez le service, et un cookie parti ailleurs
donnerait la session : ce que ces essais empêchent.
"""
from __future__ import annotations

import copy
import json
import pathlib
import re

import pytest
import requests as http

import engine_fake
from engine_fake import answer, sent
from fabrique import session_login_cases
from fabrique.auth_cases import description as auth_description
from fabrique.descriptions import DescriptionError, check_rules, check_schema
from fabrique.typescript import _auth, function_source
from oto.connectors import engine
from oto.connectors.engine import session_login, tokens, transport
from oto.connectors import serve
from oto.connectors.rules.checks import _check_signal_table, is_whole_text, whole_text_admitted
from oto.connectors.rules.session_login import (COOKIE_MAX, LOGIN_PATH, closed_page_admitted, cookie_matcher,
                                                says_closed_page, session_life, session_login_refusal)

CASES = json.loads(session_login_cases.CASES.read_text(encoding="utf-8"))
AUTH = {"kind": "session_login", "login_path": "/api/login", "login": "login", "password": "password",
        "session": {"path": "session.cookie", "pattern": "^SID=[A-Za-z0-9,-]+$"},
        "expires_in": {"path": "session.life", "default": 900}, "closed": {"path": "error", "equals": ["closed"]},
        "in": "cookie"}
FIELDS = [{"name": "login", "label": "Login", "secret": False}, {"name": "password", "label": "Password", "secret": True}]
CREDENTIAL = {"login": "someone@example.test", "password": "password-not-real"}
BASE = "https://api.example.test/v1"


def named(group: str):
    return pytest.mark.parametrize("case", CASES[group], ids=[c["name"] for c in CASES[group]])


def described(**auth) -> dict:
    built = auth_description({"auth": {**copy.deepcopy(AUTH), **auth}, "credential": copy.deepcopy(FIELDS)})
    write = copy.deepcopy(built["functions"][0])
    write.update(name="create_record", **{"class": "write"}, description="Create one record by its id.")
    write["call"]["method"] = "POST"
    built["functions"].append(write)
    return built


# --- les cas communs --------------------------------------------------------------------------------------------------

@named("patterns")
def test_a_pattern_is_admitted_or_refused_alike(case):
    assert (cookie_matcher(case["pattern"]) is not None) is case["admitted"]


@named("cookies")
def test_a_cookie_matches_whole(case):
    assert cookie_matcher(CASES["pattern"])(session_login_cases.cookie_value(case)) is case["accepted"]


@named("lives")
def test_a_life_is_read_and_bounded(case):
    assert session_life(case.get("given"), case["default"]) == case["kept"]


@named("closedPages")
def test_a_text_of_a_closed_page_is_admitted_or_refused_alike(case):
    assert closed_page_admitted(case["text"]) is case["admitted"]


@named("pages")
def test_a_page_says_the_session_closed_alike(case):
    assert says_closed_page(case["text"], session_login_cases.page_bytes(case)) is case["closed"]


@named("wholeTexts")
def test_a_text_of_a_whole_body_is_admitted_or_refused_alike(case):
    assert whole_text_admitted(case["text"]) is case["admitted"]


@named("bodies")
def test_a_whole_body_is_refused_alike(case):
    body = case["body"].encode("utf-8")
    assert is_whole_text(case["text"], body) is case["refused"]
    assert serve.holds({"text": case["text"]}, body) is case["refused"]
    assert serve.holds({"text": case["text"]}, case["body"]) is False, "un JSON qui est ce texte n'est pas un document"


def test_a_wide_class_never_lets_a_second_cookie_in():
    """`[%-z]` est une classe admise, dont l'intervalle contient le point-virgule : la garde de tout cookie le refuse."""
    matches = cookie_matcher("^SID=[%-z]+$")
    assert matches("SID=abc") and not matches("SID=a;b")


def test_the_fabrique_refuses_a_case_the_library_reads_otherwise(tmp_path):
    changed = copy.deepcopy(CASES)
    changed["cookies"][1]["accepted"] = True
    path = pathlib.Path(tmp_path, "session_login.json")
    path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(DescriptionError, match="retour a la ligne final"):
        session_login_cases.load(path)


# --- la règle 37 et le schéma -------------------------------------------------------------------------------------------

def test_a_session_is_described():
    built = described()
    check_schema(built, "session")
    check_rules(built, "session")
    source = _auth("x", AUTH)
    assert all(key in source for key in ('"loginPath": "/api/login"', '"expiresIn"', '"in": "cookie"', '"closed"'))


@pytest.mark.parametrize("path", ["api/login", "/", "/api/", "/api//login", "/../login", "/api/./login", "/api/..", "/{x}/login",
                                  "/login?x=1", "/api%2Flogin", "/api\\login", "https://other.test/login", "/login\n"])
def test_a_login_path_out_of_the_address_is_refused(path):
    assert LOGIN_PATH.fullmatch(path) is None
    assert "login_path" in session_login_refusal(described(login_path=path))
    if not path.endswith("\n"):  # le `$` du schéma, lu en Python, admet ce que la règle refuse
        with pytest.raises(DescriptionError):
            check_schema(described(login_path=path), "session")


def _host_password(d):
    d["connector"]["credential"][1]["holder"] = "host"


def _open_password(d):
    d["connector"]["credential"][1]["secret"] = False


def _error_mark(d):
    d["connector"]["errors"][0]["marks_account"] = "credential_rejected"


def _refusal_mark(d):
    d["functions"][0]["refusals"] = [{"code": "x", "when": 403, "message": "m", "marks_account": "quota_exhausted"}]


def _balance(d):
    d["connector"]["probe"] = {"function": "get_record", "balance": {"path": "x", "min": 1, "unit": "credits"}}


def _identity(d):
    d["connector"]["account_identity"] = {}


def _file_elsewhere(d):
    d["functions"][0]["output"] = {"file": {"from": "url", "auth": "account"}}


def _host_by_setting(d):
    d["connector"]["base_url"] = "https://{tenant}.example.test/v1"


def _free_address(d):
    d["connector"]["base_url"] = "{server}/api"


def _hosts_by_choice(d):
    del d["connector"]["base_url"]
    d["connector"]["base_urls"] = {"setting": "region", "values": {"eu": "https://eu.example.test", "us": "https://us.example.test"}}


def _climbing_call(d):
    d["functions"][0]["call"]["path"] = "/../records"


def _encoded_call(d):
    d["functions"][0]["call"]["path"] = "/%2e%2e/records"


@pytest.mark.parametrize("change, message", [
    (_host_password, "two different credential fields"), (_open_password, "secret field"), (_error_mark, "no marks_account"),
    (_refusal_mark, "no marks_account"), (_balance, "no probe.balance"), (_identity, "account_identity"),
    (_file_elsewhere, "session cookie"), (_climbing_call, "call.path"),
    (_host_by_setting, "fixed host"), (_free_address, "fixed host"), (_hosts_by_choice, "fixed host"), (_encoded_call, "call.path"),
    (lambda d: d["connector"]["auth"].update(password="login"), "two different credential fields"),
    (lambda d: d["connector"]["auth"].update(login="nobody"), "two different credential fields"),
    (lambda d: d["connector"]["auth"].update({"in": "header"}), "in is cookie"),
    (lambda d: d["connector"]["auth"]["session"].update(pattern="^SID=.+$"), "session.pattern"),
    (lambda d: d["connector"]["auth"]["session"].update(pattern="^SID=[z-a]+$"), "session.pattern"),
    (lambda d: d["connector"]["auth"]["expires_in"].update(default=299), "expires_in.default"),
    (lambda d: d["connector"]["auth"]["expires_in"].update(default=3601), "expires_in.default"),
    (lambda d: d["connector"]["auth"]["expires_in"].update(default=True), "expires_in.default"),
    (lambda d: d["connector"]["auth"].update(closed_page="ab"), "closed_page"),
], ids=lambda v: getattr(v, "__name__", None))
def test_rule_34_refuses(change, message):
    built = described()
    assert session_login_refusal(built) is None
    change(built)
    assert message in session_login_refusal(built)


def test_a_setting_may_follow_the_host():
    built = described()
    built["connector"]["base_url"] = "https://api.example.test/{cabinet}"
    assert session_login_refusal(built) is None
    del built["connector"]["base_url"]
    built["connector"]["base_urls"] = {"setting": "region", "values": {"eu": "https://a.example.test/eu", "us": "https://a.example.test/us"}}
    assert session_login_refusal(built) is None


def test_the_fabrique_applies_rule_34():
    built = described()
    _error_mark(built)
    with pytest.raises(DescriptionError, match="only a refused sign-in marks the account"):
        check_rules(built, "session")


@pytest.mark.parametrize("change", [
    {"in": "header"}, {"login_path": "/api/{x}"}, {"token_url": "https://x.test/t"}, {"session": {"path": "c"}},
    {"session": {"path": "c", "pattern": "^SID=.+$"}}, {"expires_in": {"default": 60}}, {"expires_in": {"default": 7200}},
    {"closed_page": "ab"}, {"closed_page": "Sign in"}, {"closed": {"text": "ERROR"}},
], ids=str)
def test_the_schema_refuses(change):
    with pytest.raises(DescriptionError):
        check_schema(described(**change), "session")


def _document(**changes) -> dict:
    """Une session dont une fonction rend un texte, annoncé aussi en `text/html`, et refuse un mot à sa place."""
    built = described(closed_page="window.location")
    fn = built["functions"][0]
    fn["refusals"] = [{"code": "no_document", "when": 200, "message": "No document.", "body": {"text": "ERROR"}}]
    fn["output"] = {"file": {"from": "body", "types": {"txt": ["text/plain", "text/html"]}, "name": {"template": "a.txt"}}}
    for key, value in changes.items():
        if key in ("from", "types", "path", "name"):
            fn["output"]["file"][key] = value
        elif key == "closed_page":
            del built["connector"]["auth"]["closed_page"]
        else:
            fn["refusals"][0][key] = value
    return built


def _judged(built: dict) -> None:
    check_schema(built, "session")
    check_rules(built, "session")


def test_a_text_announced_as_html_and_a_word_instead_of_it_are_described():
    built = _document()
    _judged(built)
    source = function_source("session", built["functions"][0])
    assert 'types: {"txt": ["text/plain", "text/html"]}' in source and 'body: {"text": "ERROR"}' in source


@pytest.mark.parametrize("changes, message", [
    ({"closed_page": None}, "'text/html' is a type a browser"),
    ({"types": {"txt": ["text/html", "text/plain"]}}, "'text/html' is a type a browser"),
    ({"types": {"txt": ["text/plain"], "csv": ["text/csv", "text/html"]}}, "'text/html' is a type a browser"),
    ({"types": {"txt": ["text/plain", "image/svg+xml"]}}, "'image/svg+xml' is a type a browser"),
    ({"from": "text", "types": {"txt": ["text/plain"]}}, "whose output.file is the body"), ({"when": 404}, "needs a 2xx status"),
    ({"when": "the body is ERROR"}, "needs an HTTP status"), ({"body": {"text": "x" * 65}}, "schema"),
    ({"body": {"text": "ERROR", "path": "a"}}, "schema"), ({"body": {"text": " ERROR"}}, "schema"),
], ids=str)
def test_the_fabrique_refuses_the_rest(changes, message):
    with pytest.raises(DescriptionError, match=re.escape(message)):
        _judged(_document(**changes))


def test_html_stays_refused_to_the_text_of_a_json_answer():
    built = _document(**{"from": "text"})
    del built["functions"][0]["refusals"]
    with pytest.raises(DescriptionError, match="'text/html' is a type a browser"):
        _judged(built)


def test_a_word_instead_of_a_document_marks_no_account():
    entry = {"code": "x", "when": 200, "message": "m", "body": {"text": "ERROR"}, "marks_account": "quota_exhausted"}
    with pytest.raises(DescriptionError, match="marks no account"):
        _check_signal_table([entry], "refusal", "session", document=True)


@pytest.mark.parametrize("placed", ["header", "constant"])
def test_no_call_sets_the_cookie_itself(placed):
    built = described()
    if placed == "header":
        built["connector"]["headers"] = {"cookie": "SID=other"}
    else:
        built["functions"][0]["call"]["constants"] = {"headers": {"Cookie": "SID=other"}}
    with pytest.raises(DescriptionError):
        check_rules(built, "session")


# --- l'exécution ----------------------------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(session_login, "SESSIONS", session_login.Sessions())
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)
    now = [1_800_000_000.0]
    monkeypatch.setattr(tokens, "_now", lambda: now[0])
    return now


def opened(cookie="SID=one", **extra):
    return answer(200, {"session": {"cookie": cookie, "life": "1800s"}}, **extra)


def play(*answers, function="get_record", credential=CREDENTIAL, description=None):
    vendor = engine_fake.Vendor(*answers)
    outcome = None
    try:
        outcome = engine.call(description or described(), function, {"id": "r-1"}, credential=credential,
                              session=engine_fake.session(vendor))
    except Exception as error:  # noqa: BLE001 — l'essai juge l'erreur
        outcome = error
    return outcome, [sent(r) for r in vendor.requests]


def said_nothing(error) -> bool:
    text = f"{error!r} {error} {error.__cause__!r}"
    return not any(secret in text for secret in (*CREDENTIAL.values(), "SID="))


def test_the_session_is_opened_then_kept(clock):
    result, (sign_in, call) = play(opened(headers={"Set-Cookie": "SID=jar; Path=/"}), answer(200, {"ok": 1}))
    assert result == {"ok": 1}
    assert (sign_in["method"], sign_in["url"], sign_in["query"], sign_in["body"]) == ("POST", f"{BASE}/api/login", [], CREDENTIAL)
    assert "cookie" not in sign_in["headers"] and call["headers"]["cookie"] == "SID=one"
    assert "authorization" not in call["headers"]
    clock[0] += 1800 - 61
    assert [r["headers"]["cookie"] for r in play(answer(200, {}))[1]] == ["SID=one"]
    clock[0] += 2
    assert len(play(opened("SID=two"), answer(200, {}))[1]) == 2, "renewed a minute before its end"
    assert not any(secret in key for key in session_login.SESSIONS.kept for secret in CREDENTIAL.values())


def test_a_cookie_left_in_the_session_of_the_host_does_not_follow():
    vendor = engine_fake.Vendor(opened(), answer(200, {}))
    shared = engine_fake.session(vendor)
    shared.cookies.set("OTHER", "account", domain="api.example.test", path="/")
    engine.call(described(), "get_record", {"id": "r-1"}, credential=CREDENTIAL, session=shared)
    assert [sent(r)["headers"].get("cookie") for r in vendor.requests] == [None, "SID=one"]


def test_a_refused_password_is_never_sent_twice(clock):
    error, requests = play(answer(401, {"message": CREDENTIAL["login"]}))
    assert isinstance(error, engine.TokenRefused) and error.credential_rejected and said_nothing(error) and len(requests) == 1
    clock[0] += 86_400
    error, requests = play()
    assert isinstance(error, engine.TokenRefused) and "nothing was sent" in str(error) and requests == []
    result, requests = play(opened(), answer(200, {"ok": 1}), credential={**CREDENTIAL, "password": "another"})
    assert result == {"ok": 1} and len(requests) == 2


@pytest.mark.parametrize("given", [
    answer(403), answer(429), answer(500, {"x": CREDENTIAL["password"]}), answer(302, headers={"Location": "https://other.test/"}),
    answer(200, text="<html>"), answer(200, {}), opened("SID=a; admin=1"), opened("SID=a\n"), opened("SID=" + "a" * COOKIE_MAX),
    answer(200, {"session": {"cookie": "SID=a"}, "pad": "x" * 70_000}),
], ids=["403", "429", "500", "redirect", "html", "no_cookie", "second_cookie", "newline", "too_long", "too_large"])
def test_another_failure_leaves_the_password_out_of_question(clock, given):
    error, requests = play(given)
    assert isinstance(error, engine.SessionUnavailable) and said_nothing(error) and len(requests) == 1
    clock[0] += 61
    assert isinstance(play(opened(), answer(200, {}))[0], dict), "the account is not marked"


def test_a_failed_sign_in_pauses_the_next_ones(clock):
    """Une minute, puis le double à chaque échec qui suit, une heure au plus ; un succès l'efface."""
    for minutes in (1, 2, 4, 8, 16, 32, 60, 60):
        assert len(play(http.exceptions.ConnectionError("refused"))[1]) == 1
        clock[0] += minutes * 60 - 1
        error, requests = play()
        assert isinstance(error, engine.SessionUnavailable) and "nothing was sent" in str(error) and requests == []
        clock[0] += 1
    play(opened(), answer(200, {}))
    assert session_login.SESSIONS.pauses == {}


def test_three_sign_ins_a_minute(clock):
    for place in range(3):
        elsewhere = described()
        elsewhere["connector"]["base_url"] = f"https://api.example.test/w{place}"
        play(opened(), answer(200, {}), description=elsewhere)
    error, requests = play()
    assert isinstance(error, engine.SessionUnavailable) and "Too many sign-ins" in str(error) and requests == []
    clock[0] += 60
    assert len(play(opened(), answer(200, {}))[1]) == 2


def test_what_no_longer_serves_is_dropped_and_what_protects_the_account_stays(clock):
    sessions = session_login.SESSIONS
    refused, failing = ({**CREDENTIAL, "password": word} for word in ("refused", "failing"))
    play(opened(), answer(200, {}))
    play(answer(401), credential=refused)
    play(answer(500), credential=failing)
    assert (len(sessions.kept), len(sessions._recent), len(sessions._locks)) == (1, 3, 0)
    clock[0] += 1800
    play(opened("SID=two"), answer(200, {}), credential={**CREDENTIAL, "password": "another"})
    assert [kept.cookie for kept in sessions.kept.values()] == ["SID=two"] and len(sessions._recent) == 1
    assert len(sessions.refused) == len(sessions.pauses) == 1


def test_calls_that_wait_for_a_credential_share_its_lock():
    sessions = session_login.Sessions()
    held = sessions.lock("a")
    assert sessions.lock("a") is held and sessions.lock("b") is not held
    del held
    assert len(sessions._locks) == 0


CLOSED = pytest.mark.parametrize("closed", [answer(401), answer(200, {"error": "closed"})], ids=["401", "sign"])


@CLOSED
def test_a_closed_session_is_opened_again_once(clock, closed):
    play(opened(), answer(200, {}))
    clock[0] += 61
    result, requests = play(closed, opened("SID=two"), answer(200, {"ok": 2}))
    assert result == {"ok": 2} and [r["headers"].get("cookie") for r in requests] == ["SID=one", None, "SID=two"]
    clock[0] += 61
    error, requests = play(closed, opened("SID=three"), closed)
    assert isinstance(error, Exception) and len(requests) == 3
    assert getattr(error, "marks_account", None) is None and said_nothing(error)


@CLOSED
def test_a_recent_session_is_not_opened_again(closed):
    error, requests = play(opened(), closed)
    assert isinstance(error, Exception) and len(requests) == 2


@CLOSED
def test_a_write_is_never_replayed(clock, closed):
    play(opened(), answer(200, {}))
    clock[0] += 61
    error, requests = play(closed, function="create_record")
    assert isinstance(error, engine.SessionUnavailable) and len(requests) == 1
    assert ("may have been done" in str(error)) is (closed["status"] == 200)
    assert len(play(opened("SID=two"), answer(200, {}), function="create_record")[1]) == 2, "the next call opens a session"


def test_a_cookie_serves_the_address_that_gave_it_only():
    play(opened(), answer(200, {}))
    elsewhere = described()
    elsewhere["connector"]["base_url"] = "https://api.example.test/v2"
    _, requests = play(opened("SID=two"), answer(200, {}), description=elsewhere)
    assert [r["headers"].get("cookie") for r in requests] == [None, "SID=two"]


def test_an_unnamed_refusal_is_masked(clock):
    play(opened(), answer(200, {}))
    clock[0] += 61
    error, _ = play(answer(401), opened("SID=two"), answer(500, {"echo": f"SID=two {CREDENTIAL['login']} {CREDENTIAL['password']}"}))
    assert isinstance(error, engine.UpstreamHTTPError) and error.body == {"echo": "[secret] [secret] [secret]"}
