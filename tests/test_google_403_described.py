"""Un 403 de Google Drive, Calendar ou Sheets nommé par la raison que donne Google, joué par le moteur sans réseau.

Drive v3 et Calendar v3 rendent l'ancien format (`error.errors[0].reason`) et, pour certaines raisons, le nouveau
(`error.details[0].reason`) ; Sheets v4 ne rend que le nouveau, et son débit en 429. Un 403 de débit est distingué
(retryable), un quota du jour aussi ; tout autre 403 reste `permission_missing`.
"""
from __future__ import annotations

import pytest

from engine_fake import Vendor, answer, session
from oto.connectors import descriptions, engine
from oto.connectors.engine import transport

TOKEN = "ya29.test-token-not-real"
CALLS = {
    "google_drive": ("get_about", {}),
    "google_drive_files": ("get_about", {}),
    "google_calendar": ("list_calendars", {}),
    "google_chat": ("list_spaces", {}),
    "google_sheets": ("get_spreadsheet", {"spreadsheet_id": "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AbCdEf"}),
}


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(transport, "_sleep", lambda seconds: None)


def _forbidden(message: str, *, legacy: str | None = None, reason: str | None = None) -> dict:
    error = {"code": 403, "message": message, "status": "PERMISSION_DENIED"}
    if legacy:
        error["errors"] = [{"message": message, "domain": "usageLimits", "reason": legacy}]
    if reason:
        error["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason,
                             "domain": "googleapis.com"}]
    return {"error": error}


def _refused(connector: str, body: dict) -> engine.Refused:
    function, arguments = CALLS[connector]
    vendor = Vendor(*[answer(403, body)] * 6)
    with pytest.raises(engine.Refused) as raised:
        engine.call(descriptions.load(connector), function, arguments, credential={}, token=TOKEN,
                    session=session(vendor))
    return raised.value


LEGACY = ["google_drive", "google_drive_files", "google_calendar"]


@pytest.mark.parametrize("connector", LEGACY)
@pytest.mark.parametrize("body, code, retryable", [
    (_forbidden("Access Not Configured.", legacy="accessNotConfigured", reason="SERVICE_DISABLED"), "api_not_enabled", False),
    (_forbidden("API disabled.", reason="SERVICE_DISABLED"), "api_not_enabled", False),
    (_forbidden("Insufficient Permission", legacy="insufficientPermissions", reason="ACCESS_TOKEN_SCOPE_INSUFFICIENT"), "scope_missing", False),
    (_forbidden("User Rate Limit Exceeded", legacy="userRateLimitExceeded"), "rate_limited", True),
    (_forbidden("Rate Limit Exceeded", legacy="rateLimitExceeded"), "rate_limited", True),
    (_forbidden("Daily Limit Exceeded", legacy="dailyLimitExceeded"), "quota_exhausted", False),
    (_forbidden("The user does not have sufficient permissions for this file.", legacy="insufficientFilePermissions"), "permission_missing", False),
    (_forbidden("The caller does not have permission"), "permission_missing", False),
])
def test_a_legacy_403_is_named_by_its_reason(connector, body, code, retryable):
    refused = _refused(connector, body)
    assert (refused.code, refused.retryable) == (code, retryable)
    assert "the reason in the response" not in str(refused)


@pytest.mark.parametrize("body, code", [
    (_forbidden("Google Sheets API has not been used in project 123 before or it is disabled.", reason="SERVICE_DISABLED"), "api_not_enabled"),
    (_forbidden("Request had insufficient authentication scopes.", reason="ACCESS_TOKEN_SCOPE_INSUFFICIENT"), "scope_missing"),
    (_forbidden("The caller does not have permission"), "permission_missing"),
])
def test_a_sheets_403_is_named_by_its_reason(body, code):
    refused = _refused("google_sheets", body)
    assert (refused.code, refused.retryable) == (code, False)
    assert "the reason in the response" not in str(refused)


def test_drive_and_calendar_name_their_own_rate_reasons():
    assert _refused("google_drive", _forbidden("x", legacy="sharingRateLimitExceeded")).code == "rate_limited"
    assert _refused("google_calendar", _forbidden("x", legacy="quotaExceeded")).code == "rate_limited"
