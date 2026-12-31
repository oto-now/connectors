"""Transport Graph commun : une lecture (GET) qui reçoit 502, 503 ou 504 est
renvoyée une seule fois, après une courte pause ; sur un 429, deux fois au plus ; une
écriture ne l'est jamais. La pause est remplacée par un enregistreur."""
import json

import pytest
import requests

from oto.tools.common import UpstreamHTTPError
from oto.tools.microsoft import CalendarClient, MailClient, _transport

G = "https://graph.microsoft.com/v1.0"


class _Answer:
    """A Graph answer: JSON payload or streamed chunks, `closed` once closed."""

    def __init__(self, status_code=200, payload=None, headers=None, chunks=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self._chunks = list(chunks) if chunks is not None else None
        self.read = 0
        self.closed = False
        self.url = ""
        self.request = None

    @property
    def content(self):
        if self._chunks is not None:
            return b"".join(self._chunks)
        return b"" if self._payload is None else json.dumps(self._payload).encode()

    @property
    def text(self):
        return self.content.decode(errors="replace")

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload

    def iter_content(self, chunk_size=1):
        for chunk in self._chunks or [self.content]:
            self.read += 1
            yield chunk

    def close(self):
        self.closed = True


def _gateway(status=502, headers=None):
    return _Answer(status, {"error": {"code": "UnknownError", "message": ""}}, headers=headers)


class _Recording(requests.Session):
    def __init__(self, responses):
        super().__init__()
        self.responses = list(responses)
        self.seen = []

    def request(self, method, url, **kwargs):
        self.seen.append({"method": method, "url": url, **kwargs})
        return self.responses.pop(0)


@pytest.fixture
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(_transport, "_sleep", slept.append)
    monkeypatch.setattr(_transport, "_random", lambda: 0.0)
    return slept


def _client(*responses, cls=CalendarClient):
    session = _Recording(responses)
    return cls("AT-personne", session=session), session


def test_get_502_puis_200_un_seul_reessai(waits):
    first = _gateway(502)
    client, session = _client(first, _Answer(payload={"id": "u1"}))
    assert client.get_me() == {"id": "u1"}
    assert [c["method"] for c in session.seen] == ["GET", "GET"]
    assert session.seen[0] == session.seen[1]  # même requête, jeton compris
    assert waits == [_transport.DEFAULT_RETRY_WAIT_S] and first.closed


@pytest.mark.parametrize("status", [502, 503, 504])
def test_chaque_statut_de_passerelle_est_reessaye(waits, status):
    client, session = _client(_gateway(status), _Answer(payload={"id": "u1"}))
    assert client.get_me() == {"id": "u1"} and len(session.seen) == 2


def test_get_504_deux_fois_l_erreur_remonte_apres_deux_appels(waits):
    client, session = _client(_gateway(504), _gateway(504))
    with pytest.raises(UpstreamHTTPError) as e:
        client.get_me()
    assert e.value.status_code == 504 and e.value.service == "microsoft"
    assert len(session.seen) == 2 and len(waits) == 1


@pytest.mark.parametrize("method", ["POST", "PATCH", "PUT", "DELETE"])
def test_une_ecriture_n_est_jamais_renvoyee(waits, method):
    client, session = _client(_gateway(502))
    with pytest.raises(UpstreamHTTPError) as e:
        client._json(method, "/me/events", json={"subject": "x"})
    assert e.value.status_code == 502 and len(session.seen) == 1 and waits == []


@pytest.mark.parametrize("status", [500, 404])
def test_autres_statuts_non_reessayes(waits, status):
    client, session = _client(_Answer(status, {"error": {"code": "x"}}))
    with pytest.raises(UpstreamHTTPError):
        client.get_me()
    assert len(session.seen) == 1 and waits == []


def _throttled(headers=None, message="Application is over its MailboxConcurrency limit."):
    return _Answer(429, {"error": {"code": "ApplicationThrottled", "message": message}},
                   headers=headers)


def test_429_attend_le_delai_donne_puis_relit(waits, monkeypatch):
    monkeypatch.setattr(_transport, "_random", lambda: 0.5)
    first = _throttled({"Retry-After": "3"})
    client, session = _client(first, _throttled(), _Answer(payload={"id": "u1"}))
    assert client.get_me() == {"id": "u1"}
    assert waits == [3.5, 1.5] and first.closed  # délai donné, sinon défaut ; part au hasard
    assert session.seen[0] == session.seen[1] == session.seen[2]


def test_429_persistant_dit_de_lire_un_par_un(waits):
    client, session = _client(*[_throttled({"Retry-After": "1"}) for _ in range(3)])
    with pytest.raises(_transport.MailboxBusy, match="one item at a time") as e:
        client.get_me()
    assert e.value.status_code == 429 and e.value.retry_after == 1.0
    assert len(session.seen) == 3 and waits == [1.0, 1.0]


def test_429_d_un_autre_motif_garde_son_erreur(waits):
    client, session = _client(*[_throttled(message="Too many requests") for _ in range(3)])
    with pytest.raises(UpstreamHTTPError) as e:
        client.get_me()
    assert type(e.value) is UpstreamHTTPError and len(session.seen) == 3


def test_429_au_delai_trop_long_remonte_sans_attendre(waits):
    client, session = _client(_throttled({"Retry-After": "11"}))
    with pytest.raises(_transport.MailboxBusy) as e:
        client.get_me()
    assert e.value.retry_after == 11.0 and len(session.seen) == 1 and waits == []


@pytest.mark.parametrize("method", ["POST", "PATCH", "PUT", "DELETE"])
def test_429_une_ecriture_n_est_jamais_renvoyee(waits, method):
    refused = _throttled({"Retry-After": "1"})
    refused.request = requests.Request(method, f"{G}/me/messages")
    client, session = _client(refused)
    with pytest.raises(UpstreamHTTPError) as e:
        client._json(method, "/me/messages", json={"subject": "x"})
    assert type(e.value) is UpstreamHTTPError and e.value.status_code == 429
    assert len(session.seen) == 1 and waits == []


def test_piece_jointe_429_attend_puis_se_lit(waits):
    meta = _Answer(payload={"@odata.type": "#microsoft.graph.fileAttachment",
                            "name": "scan.pdf", "contentType": "application/pdf", "size": 4})
    refused = _throttled({"Retry-After": "2"})
    client, session = _client(meta, refused, _Answer(chunks=[b"%PDF"]), cls=MailClient)
    assert client.get_attachment_content("m", "a", max_bytes=10).content == b"%PDF"
    assert waits == [2.0] and refused.closed and refused.read == 0


def test_piece_jointe_429_persistant_dit_de_lire_un_par_un(waits):
    client, _ = _client(*[_throttled() for _ in range(3)], cls=MailClient)
    with pytest.raises(_transport.MailboxBusy, match="attachments included"):
        client.get_attachment_content("m", "a", max_bytes=10)


def test_retry_after_court_respecte(waits):
    client, session = _client(_gateway(503, {"Retry-After": "2"}), _Answer(payload={"id": "u1"}))
    assert client.get_me() == {"id": "u1"}
    assert waits == [2.0] and len(session.seen) == 2


def test_retry_after_trop_long_pas_de_reessai(waits):
    client, session = _client(_gateway(503, {"Retry-After": "120"}))
    with pytest.raises(UpstreamHTTPError) as e:
        client.get_me()
    assert e.value.status_code == 503 and len(session.seen) == 1 and waits == []


def test_pagination_une_page_suivante_est_reessayee(waits):
    next_link = f"{G}/me/events?$skiptoken=abc"
    client, session = _client(
        _Answer(payload={"value": [{"id": "e1"}], "@odata.nextLink": next_link}),
        _gateway(504),
        _Answer(payload={"value": [{"id": "e2"}]}))
    assert client._paged("/me/events", limit=10) == [{"id": "e1"}, {"id": "e2"}]
    assert [c["url"] for c in session.seen] == [f"{G}/me/events", next_link, next_link]
    assert len(waits) == 1


def test_recherche_de_courrier_reessayee_avec_ses_en_tetes(waits):
    client, session = _client(_gateway(504), _Answer(payload={"value": [{"id": "m1"}]}),
                              cls=MailClient)
    assert client.search_messages("facture", top=1) == [{"id": "m1"}]
    first, second = session.seen
    assert first == second and second["headers"]["Prefer"].startswith('IdType="ImmutableId"')


def test_lecture_en_flux_reessayee_sans_relire_le_premier_flux(waits):
    meta = _Answer(payload={"@odata.type": "#microsoft.graph.fileAttachment",
                            "name": "scan.pdf", "contentType": "application/pdf", "size": 3})
    refused = _Answer(502, chunks=[b"<html>gateway</html>"])
    body = _Answer(chunks=[b"%PD", b"F"], headers={"Content-Type": "application/pdf"})
    client, session = _client(meta, refused, body, cls=MailClient)
    got = client.get_attachment_content("m", "a", max_bytes=10)
    assert got.content == b"%PDF"
    assert [c["url"].rsplit("/", 1)[-1] for c in session.seen] == ["a", "$value", "$value"]
    assert all(c["stream"] is True for c in session.seen)
    assert refused.closed and refused.read == 0 and body.closed
