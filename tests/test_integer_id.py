"""A numeric identifier leaves as the number given, or not at all."""
import io

import pytest
import requests

from oto.tools.affinity.client import AffinityClient
from oto.tools.brevo.client import BrevoClient
from oto.tools.common import FieldFilter
from oto.tools.common.integer_id import integer_id
from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.inqom.client import InqomClient
from oto.tools.pennylane import PennylaneClient
from oto.tools.pennylane_firm.client import PennylaneFirmClient

ANOTHER = [True, False, 1.9, "1_2", "+12", "-1", -1, 0, "", " ", "1.0", "\uff11\uff12", None, float("nan"), float("inf"), 2.0 ** 60, "9" * 30]


@pytest.mark.parametrize("value, number", [(12, 12), ("12", 12), (" 12 ", 12), (12.0, 12), (2 ** 60, 2 ** 60)])
def test_an_identifier_is_read_without_rounding(value, number):
    read = integer_id(value, "id")
    assert read == number and type(read) is int


@pytest.mark.parametrize("value", ANOTHER)
def test_what_would_name_another_object_is_refused(value):
    with pytest.raises(PathSegmentRefused) as refusal:
        integer_id(value, "contact_id")
    assert str(refusal.value) == "contact_id must be a whole number: give the id a list or search function returns."


PENNYLANE = lambda: PennylaneClient(api_key="k", field_filter=FieldFilter())  # noqa: E731
FIRM = lambda: PennylaneFirmClient("k")  # noqa: E731


@pytest.mark.parametrize("value", [True, 1.9, "1_2", "+12"])
@pytest.mark.parametrize("call", [
    lambda v: PENNYLANE().delete_customer_contact(1, v),
    lambda v: PENNYLANE().update_quote_status(v, "accepted"),
    lambda v: PENNYLANE().letter_ledger_entry_lines([v, 2]),
    lambda v: FIRM().upload_dms_file(v, io.BytesIO(b"x"), "a.pdf", 1),
    lambda v: FIRM().upload_dms_file(1, io.BytesIO(b"x"), "a.pdf", v),
    lambda v: FIRM().create_dms_folder(v, "name"),
    lambda v: FIRM().create_dms_folder(1, "name", v),
    lambda v: InqomClient(client_id="i", client_secret="s", username="u", password="p").create_entries(v, [{"JournalId": 1}]),
    lambda v: AffinityClient(api_key="k").delete_note(v),
    lambda v: BrevoClient(api_key="k").get_template_file(v),
])
def test_a_client_refuses_it_before_a_request(monkeypatch, call, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        call(value)
