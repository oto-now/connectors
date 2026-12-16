"""Le transport épinglé de la garde commune (`oto.tools.common.url_guard.pinned_session`) et ses usages par défaut.

La résolution est simulée (`url_guard.socket.getaddrinfo`) et l'ouverture de la socket passe par `url_guard._open`,
remplacée ici pour noter l'adresse jointe puis se connecter à un petit serveur local ; la négociation TLS
(`ssl.SSLContext.wrap_socket`) est notée (nom annoncé, vérification) puis laissée en clair vers ce serveur. La requête
suit le vrai chemin de `requests` et d'urllib3, sans réseau.
"""
from __future__ import annotations

import ast
import asyncio
import contextvars
import http.server
import logging
import pathlib
import socket
import ssl
import subprocess
import sys
import textwrap
import threading
import time
from types import SimpleNamespace

import pytest
import requests
from requests.adapters import HTTPAdapter

import files_fake
from oto.connectors import files
from oto.connectors.custom_api import OpenAPIRefused, openapi
from oto.connectors.engine import run as engine_run
from oto.connectors.engine import transport as engine_transport
from oto.connectors.engine.errors import AddressRefused
from oto.connectors.engine.request import Request
from oto.tools.common import url_guard
from oto.tools.inqom import client as inqom_client
from oto.tools.lemlist import client as lm
from oto.tools.threecx import ThreeCXClient
from oto.tools.threecx import auth as threecx_auth
from pinned_fake import FakePinned

PUBLIC = "93.184.216.34"
NAME = "files.example.test"


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (http.server)
        self.server.seen.append({"path": self.path, "host": self.headers.get("Host")})
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "http://elsewhere.example.test/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    httpd.seen = []
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def network(monkeypatch, server):
    """Résolutions et ouvertures notées : tout nom résout vers `PUBLIC` (sauf réglage du test), toute socket ouverte
    va au serveur local, quelle que soit l'adresse demandée."""
    noted = SimpleNamespace(resolved=[], opened=[], answer=[PUBLIC], tls=[], fail=set(), first=None)

    def getaddrinfo(host, port, *args, **kwargs):
        noted.resolved.append(host)
        answer = noted.first if noted.first is not None and len(noted.resolved) == 1 else noted.answer
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                 (a, port)) for a in answer]

    def open_(address, port, timeout, source_address, socket_options):
        noted.opened.append((address, port))
        if address in noted.fail:
            raise ConnectionRefusedError(f"refused by {address}")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)  # no resolution: `getaddrinfo` is the fake here
        sock.settimeout(timeout)
        sock.connect(server.server_address)
        return sock

    def wrap_socket(context, sock, *args, server_hostname=None, **kwargs):
        noted.tls.append({"server_hostname": server_hostname, "check_hostname": context.check_hostname,
                          "verify_mode": context.verify_mode})
        return sock

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(url_guard, "_open", open_)
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", wrap_socket)
    return noted


def _url(server, path="/doc"):
    return f"https://{NAME}:{server.server_address[1]}{path}"


def test_le_cas_nominal_passe(network, server):
    response = url_guard.pinned_session().get(_url(server), timeout=5)
    assert response.status_code == 200 and response.content == b"ok"


def test_la_connexion_part_vers_l_adresse_verifiee_sans_seconde_resolution(network, server):
    url_guard.pinned_session().get(_url(server), timeout=5)
    assert network.resolved == [NAME]
    assert network.opened == [(PUBLIC, server.server_address[1])]


def test_host_garde_le_nom_d_origine(network, server):
    url_guard.pinned_session().get(_url(server), timeout=5)
    assert server.seen == [{"path": "/doc", "host": f"{NAME}:{server.server_address[1]}"}]


@pytest.mark.parametrize("answer", [["10.0.0.7"], ["127.0.0.1"], ["169.254.169.254"], ["fd00::1"],
                                    [PUBLIC, "192.168.1.2"]])
def test_un_nom_qui_resout_vers_une_adresse_privee_est_refuse(network, server, answer):
    network.answer = answer
    with pytest.raises(url_guard.PinRefused, match="non-public") as refused:
        url_guard.pinned_session().get(_url(server), timeout=5)
    assert NAME not in str(refused.value) and not any(a in str(refused.value) for a in answer)
    assert network.opened == [] and server.seen == []


def test_une_redirection_n_est_jamais_suivie(network, server):
    response = url_guard.pinned_session().get(_url(server, "/redirect"), timeout=5)
    assert response.status_code == 302
    assert [s["path"] for s in server.seen] == ["/redirect"]
    assert network.resolved == [NAME]


def test_les_variables_de_proxy_sont_ignorees(monkeypatch, network, server):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://proxy.invalid:3128")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    session = url_guard.pinned_session()
    assert session.trust_env is False
    assert session.get(_url(server), timeout=5).status_code == 200
    assert network.resolved == [NAME] and network.opened == [(PUBLIC, server.server_address[1])]


def test_un_proxy_explicite_est_refuse(network, server):
    with pytest.raises(ValueError, match="proxy"):
        url_guard.pinned_session().get(_url(server), timeout=5, proxies={"https": "http://proxy.invalid:3128"})
    assert server.seen == []


def test_tls_garde_le_nom_pour_le_sni_et_le_certificat(network, server):
    """La socket va à l'adresse vérifiée ; TLS est négocié pour le nom d'origine (SNI et vérification du certificat)."""
    url_guard.pinned_session().get(_url(server), timeout=5)
    assert network.opened == [(PUBLIC, server.server_address[1])]
    assert network.tls == [{"server_hostname": NAME, "check_hostname": True, "verify_mode": ssl.CERT_REQUIRED}]


def test_verify_false_est_refuse(network, server):
    with pytest.raises(url_guard.PinRefused, match="certificate"):
        url_guard.pinned_session().get(_url(server), timeout=5, verify=False)
    assert network.opened == [] and server.seen == []


def test_http_est_refuse_par_l_adaptateur(network, server):
    """L'adaptateur refuse http lui-même, sans pré-vérification de l'appelant."""
    with pytest.raises(url_guard.PinRefused, match="https"):
        url_guard.pinned_session().get(f"http://{NAME}:{server.server_address[1]}/doc", timeout=5)
    with pytest.raises(url_guard.PinRefused, match="https"):
        url_guard.PinnedAdapter().send(requests.Request("GET", f"http://{NAME}/doc").prepare())
    assert network.opened == [] and server.seen == []


def test_un_essai_par_adresse_au_plus_MAX_CONNECT_ATTEMPTS(network, server):
    addresses = ["93.184.216.31", "93.184.216.32", "93.184.216.33", "93.184.216.35", "93.184.216.36"]
    network.answer = addresses
    network.fail = set(addresses)
    with pytest.raises(requests.ConnectionError):
        url_guard.pinned_session().get(_url(server), timeout=5)
    assert [a for a, _ in network.opened] == addresses[:url_guard.MAX_CONNECT_ATTEMPTS]


def test_une_adresse_qui_echoue_passe_a_la_suivante(network, server):
    network.answer = ["93.184.216.31", PUBLIC]
    network.fail = {"93.184.216.31"}
    assert url_guard.pinned_session().get(_url(server), timeout=5).status_code == 200
    assert [a for a, _ in network.opened] == ["93.184.216.31", PUBLIC]


@pytest.mark.parametrize("url, host", [
    ("https://Files.EXAMPLE.test/doc", "files.example.test"),
    ("https://bücher.example.test/doc", "xn--bcher-kva.example.test"),
    ("https://[2606:4700::1111]/doc", "2606:4700::1111"),
])
def test_l_hote_verifie_est_celui_de_la_connexion(network, url, host):
    literal = ":" in host  # une IP littérale ne passe pas par la résolution : elle est sa propre réponse
    network.answer = ["2606:4700::1111"] if literal else [PUBLIC]
    url_guard.assert_public_https_url(url)
    assert network.resolved == ([] if literal else [host])
    with url_guard.pinned_session() as session:
        session.get(url, timeout=5)
    assert network.resolved == ([] if literal else [host, host])
    assert [a for a, _ in network.opened] == ["2606:4700::1111" if literal else PUBLIC]


# --- Les usages : le transport épinglé par défaut, la session du consommateur sinon ------------------------------


class _GuardedAdapter(HTTPAdapter):
    #: Tient lieu d'un transport du consommateur qui garde ses connexions (le marqueur de `url_guard.PinnedAdapter`).
    guarded_transport = True


class _Recorder:
    """Tient lieu d'une session : note ses GET, rend `response`, note sa fermeture ; son adaptateur porte le marqueur
    `guarded_transport`, sauf `guarded=False`."""

    def __init__(self, response, guarded=True):
        self.response, self.calls, self.closed = response, [], False
        self.adapter = _GuardedAdapter() if guarded else HTTPAdapter()

    def get_adapter(self, url):
        return self.adapter

    def get(self, url, **kwargs):
        self.calls.append(url)
        return self.response

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True
        return False


def _pinned(monkeypatch, module, response):
    made = []

    def factory():
        made.append(_Recorder(response))
        return made[-1]

    monkeypatch.setattr(module, "pinned_session", factory)
    return made


class _Doc:
    status_code = 200
    headers: dict = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, size):
        yield b'{"openapi": "3.0.0"}'

    def close(self):
        pass


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr(url_guard.socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(2, 1, 6, "", (PUBLIC, port))])


def test_read_url_passe_par_le_transport_epingle_et_le_ferme(monkeypatch, public_dns):
    made = _pinned(monkeypatch, openapi, _Doc())
    assert openapi.read_url("https://docs.example.test/openapi.json") == '{"openapi": "3.0.0"}'
    assert [m.calls for m in made] == [["https://docs.example.test/openapi.json"]]
    assert made[0].closed


def test_read_url_garde_la_session_fournie_sans_la_fermer(monkeypatch, public_dns):
    made = _pinned(monkeypatch, openapi, _Doc())
    given = _Recorder(_Doc())
    openapi.read_url("https://docs.example.test/openapi.json", session=given)
    assert made == [] and given.calls == ["https://docs.example.test/openapi.json"] and not given.closed


def test_read_url_un_refus_a_la_connexion_est_un_refus_openapi_sans_l_hote(network, server):
    network.first, network.answer = [PUBLIC], ["10.0.0.7"]
    with pytest.raises(OpenAPIRefused) as refused:
        openapi.read_url(_url(server))
    assert NAME not in str(refused.value) and "10.0.0.7" not in str(refused.value)
    assert network.opened == []


def test_lemlist_transcription_par_le_transport_epingle_et_le_ferme(monkeypatch, public_dns):
    class _Transcript(_Doc):
        def iter_content(self, chunk_size):
            yield b'{"text": "Hello"}'

    made = _pinned(monkeypatch, lm, _Transcript())
    url = "https://files.example.test/t/act_1.json?X-Signature=abc"
    monkeypatch.setattr(lm.LemlistClient, "get_call",
                        lambda self, call_id: {"success": True, "data": {"transcriptUrl": url}})
    assert lm.LemlistClient(api_key="k").get_call_transcript("act_1") == {"text": "Hello"}
    assert [m.calls for m in made] == [[url]] and made[0].closed


def _inqom(monkeypatch):
    client = inqom_client.InqomClient(client_id="i", client_secret="s", username="u", password="p")
    monkeypatch.setattr(client, "get_accounting_document",
                        lambda d, doc: {"Id": doc, "Url": "https://store.example.test/f/55.pdf"})
    return client


class _Pdf(_Doc):
    headers = {"Content-Type": "application/pdf"}

    def iter_content(self, chunk_size):
        yield b"%PDF-1.7"


def test_inqom_document_par_le_transport_epingle_et_le_ferme(monkeypatch, public_dns):
    made = _pinned(monkeypatch, inqom_client, _Pdf())
    out = _inqom(monkeypatch).download_document(12, 55)
    assert out["content"] == b"%PDF-1.7"
    assert [m.calls for m in made] == [["https://store.example.test/f/55.pdf"]] and made[0].closed


def test_inqom_document_par_la_session_fournie(monkeypatch, public_dns):
    made = _pinned(monkeypatch, inqom_client, _Pdf())
    given = _Recorder(_Pdf())
    _inqom(monkeypatch).download_document(12, 55, session=given)
    assert made == [] and given.calls == ["https://store.example.test/f/55.pdf"] and not given.closed


def test_fichier_sans_authentification_par_le_transport_epingle_ferme_apres_usage():
    with files._bare(requests.Session(), "https://store.example.test/f.mp3") as bare:
        adapter = bare.get_adapter("https://store.example.test/f.mp3")
        assert isinstance(adapter, url_guard.PinnedAdapter)
        assert bare.trust_env is False
    assert adapter.poolmanager.pools._container == {}


def test_fichier_un_adaptateur_sans_marqueur_n_est_pas_une_garde():
    class _Consumer(HTTPAdapter):
        pass

    consumer = requests.Session()
    consumer.mount("https://", _Consumer())
    with files._bare(consumer, "https://store.example.test/f.mp3") as bare:
        assert isinstance(bare.get_adapter("https://store.example.test/f.mp3"), url_guard.PinnedAdapter)


def test_fichier_un_adaptateur_marque_est_garde_et_jamais_ferme():
    class _Guarded(HTTPAdapter):
        guarded_transport = True

        def close(self):
            pytest.fail("the consumer's adapter belongs to the client")

    consumer = requests.Session()
    consumer.headers["Authorization"] = "Bearer k"
    adapter = _Guarded()
    consumer.mount("https://", adapter)
    with files._bare(consumer, "https://store.example.test/f.mp3") as bare:
        assert bare.get_adapter("https://store.example.test/f.mp3") is adapter
        assert "Authorization" not in bare.headers


def test_fichier_un_refus_a_la_connexion_est_un_refus_de_telechargement(network, server):
    network.first, network.answer = [PUBLIC], ["10.0.0.7"]
    answer = files_fake.answer({"status": 200, "headers": {"Content-Type": "application/json"},
                                "json": {"call": {"recording": _url(server, "/f.mp3")}}})
    with pytest.raises(files.FileOutputError) as refused:
        files.file_output("aircall", "get_call_recording", answer=answer, args={"call_id": 1},
                          session=requests.Session(), base_url="https://api.example.test")
    assert refused.value.code == "file_download_refused"
    assert NAME not in str(refused.value) and "10.0.0.7" not in str(refused.value)
    assert network.opened == []


def test_moteur_un_refus_a_la_connexion_est_une_adresse_refusee(network, server):
    network.answer = ["10.0.0.7"]
    target = engine_transport.Target(label="Vendor", base_url=f"https://{NAME}:{server.server_address[1]}",
                                     timeout_s=5)
    with engine_run._session() as session, pytest.raises(AddressRefused) as refused:
        engine_transport.send(session, target, Request("GET", "/v1/items", (), {}))
    assert NAME not in str(refused.value) and "10.0.0.7" not in str(refused.value)
    assert network.opened == []


def test_moteur_sans_session_sur_le_transport_epingle():
    session = engine_run._session()
    assert isinstance(session.get_adapter("https://api.example.test/"), url_guard.PinnedAdapter)
    assert session.trust_env is False


def _token_reply(url, **kw):
    return SimpleNamespace(status_code=200, headers={}, json=lambda: {
        "Status": "AuthSuccess", "Token": {"access_token": "t", "expires_in": 3600}})


def test_threecx_jeton_par_le_transport_epingle_ferme_et_seulement_sans_cache(monkeypatch, public_dns):
    client = ThreeCXClient("https://pbx.example.test", username="u", password="p")
    assert isinstance(client.session.get_adapter("https://pbx.example.test/"), url_guard.PinnedAdapter)
    made = []
    monkeypatch.setattr(threecx_auth, "pinned_session",
                        lambda: made.append(FakePinned(post=_token_reply)) or made[-1])
    threecx_auth._TOKEN_CACHE.clear()
    try:
        for _ in range(2):
            assert threecx_auth.get_access_token("https://pbx.example.test", key="k-pinned", username="u",
                                                 password="p") == "t"
    finally:
        threecx_auth._TOKEN_CACHE.clear()
    assert len(made) == 1 and made[0].closed


# --- Échéance globale de connexion --------------------------------------------------------------------------------


class _Clock:
    """L'horloge de l'échéance (`url_guard._clock`), avancée à la main."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    ticking = _Clock()
    monkeypatch.setattr(url_guard, "_clock", ticking)
    return ticking


def _slow_attempts(monkeypatch, clock, seconds):
    """Chaque essai de connexion coûte `seconds` à l'horloge puis expire ; note le délai qu'il a reçu."""
    given = []

    def open_(address, port, timeout, source_address, socket_options):
        given.append((address, timeout))
        clock.now += seconds
        raise socket.timeout("timed out")

    monkeypatch.setattr(url_guard, "_open", open_)
    return given


def test_chaque_essai_recoit_le_delai_ou_le_reste_de_l_echeance(monkeypatch, network, server, clock):
    addresses = ["93.184.216.31", "93.184.216.32", "93.184.216.33"]
    network.answer = addresses
    given = _slow_attempts(monkeypatch, clock, 4)
    with pytest.raises(requests.ConnectTimeout):
        url_guard.pinned_session().get(_url(server), timeout=5)
    # Échéance : 3 × 5 s. Les essais coûtent 4 s chacun : 5, 5, puis le reste, 15 - 8 = 7, borné à 5.
    assert given == [(addresses[0], 5.0), (addresses[1], 5.0), (addresses[2], 5.0)]


def test_l_echeance_epuisee_arrete_les_essais(monkeypatch, network, server, clock):
    addresses = ["93.184.216.31", "93.184.216.32", "93.184.216.33"]
    network.answer = addresses
    given = _slow_attempts(monkeypatch, clock, 8)
    with pytest.raises(requests.ConnectTimeout):
        url_guard.pinned_session().get(_url(server), timeout=5)
    # 8 s au premier essai, 8 s au second (qui reçoit min(5, 7) = 5) : l'échéance de 15 s est passée, plus d'essai.
    assert given == [(addresses[0], 5.0), (addresses[1], 5.0)]


def test_le_reste_de_l_echeance_borne_un_essai(monkeypatch, network, server, clock):
    addresses = ["93.184.216.31", "93.184.216.32", "93.184.216.33"]
    network.answer = addresses
    given = _slow_attempts(monkeypatch, clock, 6.5)
    with pytest.raises(requests.ConnectTimeout):
        url_guard.pinned_session().get(_url(server), timeout=5)
    assert given == [(addresses[0], 5.0), (addresses[1], 5.0), (addresses[2], 2.0)]


def test_la_resolution_est_bornee(monkeypatch, network, server):
    """Une résolution qui ne répond pas expire au délai de connexion : aucune socket n'est ouverte."""
    release = threading.Event()

    def hanging(host, port, *args, **kwargs):
        release.wait(10)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (PUBLIC, port))]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", hanging)
    try:
        with pytest.raises(requests.ConnectTimeout):
            url_guard.pinned_session().get(_url(server), timeout=0.2)
    finally:
        release.set()
    assert network.opened == [] and server.seen == []


def test_sans_delai_un_essai_attend_le_delai_par_defaut(monkeypatch, network, server):
    given = []

    def open_(address, port, timeout, source_address, socket_options):
        given.append(timeout)
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(url_guard, "_open", open_)
    with pytest.raises(requests.ConnectionError):
        url_guard.pinned_session().get(_url(server))
    assert given == [url_guard.DEFAULT_CONNECT_TIMEOUT]


# --- verify : True ou le chemin d'un paquet d'autorités, rien d'autre --------------------------------------------


@pytest.mark.parametrize("verify", [False, "", None, 0, 1, b"/etc/ssl/certs/ca.pem"])
def test_un_verify_qui_n_est_ni_true_ni_un_chemin_est_refuse(network, server, verify):
    with pytest.raises(url_guard.PinRefused, match="certificate"):
        url_guard.PinnedAdapter().send(requests.Request("GET", _url(server)).prepare(), timeout=5, verify=verify)
    assert network.opened == [] and server.seen == []


def test_un_verify_chemin_est_admis(monkeypatch, network, server, tmp_path):
    bundle = tmp_path / "ca.pem"
    bundle.write_text("")
    seen = []

    def send(self, request, **kwargs):
        seen.append(kwargs["verify"])
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(HTTPAdapter, "send", send)
    response = url_guard.PinnedAdapter().send(requests.Request("GET", _url(server)).prepare(), timeout=5,
                                              verify=str(bundle))
    assert response.status_code == 200 and seen == [str(bundle)]


# --- Message uniforme du pré-contrôle -----------------------------------------------------------------------------


@pytest.mark.parametrize("answer", [[], ["10.0.0.7"], OSError("name or service not known")])
def test_le_pre_controle_refuse_d_un_seul_message_sans_l_hote(monkeypatch, answer):
    def getaddrinfo(host, port, *args, **kwargs):
        if isinstance(answer, Exception):
            raise answer
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (a, port)) for a in answer]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    with pytest.raises(ValueError) as refused:
        url_guard.assert_public_https_url(f"https://{NAME}/doc")
    assert str(refused.value) == url_guard.REFUSED_HOST
    assert NAME not in str(refused.value) and "10.0.0.7" not in str(refused.value)


def test_le_pre_controle_ne_recopie_pas_une_adresse_qui_n_est_pas_https():
    with pytest.raises(ValueError, match="https") as refused:
        url_guard.assert_public_https_url(f"http://{NAME}/doc")
    assert NAME not in str(refused.value)


@pytest.mark.parametrize("answer", [["10.0.0.7"], []])
def test_read_url_refuse_d_un_seul_message_sans_l_hote(monkeypatch, answer):
    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda host, port, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (a, port)) for a in answer])
    with pytest.raises(OpenAPIRefused) as refused:
        openapi.read_url(f"https://{NAME}/openapi.json")
    assert openapi.ADDRESS_REFUSED in str(refused.value)
    assert NAME not in str(refused.value) and "10.0.0.7" not in str(refused.value)


def test_inqom_et_3cx_refusent_sans_l_hote(monkeypatch):
    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda host, port, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.0.0.7", port))])
    with pytest.raises(ValueError) as refused:
        _inqom(monkeypatch).download_document(12, 55)
    assert str(refused.value) == url_guard.REFUSED_HOST
    with pytest.raises(ValueError) as refused:
        ThreeCXClient("https://pbx.example.test", username="u", password="p")._request("/Users")
    assert str(refused.value) == url_guard.REFUSED_HOST


# --- Le marqueur exigé d'une session fournie ----------------------------------------------------------------------


def test_un_marqueur_absent_refuse_la_session_fournie_partout(monkeypatch, public_dns):
    plain = _Recorder(_Doc(), guarded=False)
    with pytest.raises(url_guard.PinRefused, match="guarded_transport"):
        openapi.read_url("https://docs.example.test/openapi.json", session=plain)
    with pytest.raises(url_guard.PinRefused, match="guarded_transport"):
        _inqom(monkeypatch).download_document(12, 55, session=_Recorder(_Pdf(), guarded=False))
    session = requests.Session()
    with pytest.raises(url_guard.PinRefused, match="guarded_transport"):
        ThreeCXClient("https://pbx.example.test", username="u", password="p", session=session)
    with pytest.raises(url_guard.PinRefused, match="guarded_transport"):
        threecx_auth.get_access_token("https://pbx.example.test", key="k-unmarked", username="u", password="p",
                                      session=session)
    assert plain.calls == []


def test_inqom_le_marqueur_est_exige_a_chaque_saut(monkeypatch, public_dns):
    class _Redirect(_Doc):
        status_code = 302
        headers = {"Location": "https://other.example.test/f/55.pdf"}

    class _ByHost(_Recorder):
        def get_adapter(self, url):
            return _GuardedAdapter() if "store.example.test" in url else HTTPAdapter()

    given = _ByHost(_Redirect())
    with pytest.raises(url_guard.PinRefused, match="guarded_transport"):
        _inqom(monkeypatch).download_document(12, 55, session=given)
    assert given.calls == ["https://store.example.test/f/55.pdf"]


def test_le_marqueur_se_lit_sur_l_adaptateur_de_l_adresse():
    session = requests.Session()
    assert url_guard.guards_its_connections(session, "https://x.example.test/") is False
    session.mount("https://x.example.test/", _GuardedAdapter())
    assert url_guard.guards_its_connections(session, "https://x.example.test/a") is True
    assert url_guard.guards_its_connections(session, "https://y.example.test/a") is False
    assert url_guard.guards_its_connections(object(), "https://x.example.test/") is False
    assert url_guard.guards_its_connections(url_guard.pinned_session(), "https://x.example.test/") is True


# --- Fermeture du client 3CX --------------------------------------------------------------------------------------


def test_threecx_close_ferme_la_session_epinglee_qu_il_a_ouverte(monkeypatch):
    closed = []
    client = ThreeCXClient("https://pbx.example.test", username="u", password="p")
    monkeypatch.setattr(client.session, "close", lambda: closed.append(True))
    client.close()
    assert closed == [True]


def test_threecx_with_ferme_la_session_epinglee():
    with ThreeCXClient("https://pbx.example.test", username="u", password="p") as client:
        session = client.session
        adapter = session.get_adapter("https://pbx.example.test/")
        adapter.poolmanager.connection_from_url("https://pbx.example.test/")
        assert adapter.poolmanager.pools._container != {}
    assert adapter.poolmanager.pools._container == {}


def test_threecx_close_laisse_ouverte_la_session_du_consommateur():
    class _Consumer(requests.Session):
        def close(self):
            pytest.fail("the consumer's session stays open")

    session = _Consumer()
    session.mount("https://", _GuardedAdapter())
    with ThreeCXClient("https://pbx.example.test", username="u", password="p", session=session) as client:
        assert client.session is session


# --- Plafond des fils de résolution, regroupement des résolutions en cours ----------------------------------------


def _resolution_threads():
    return [t for t in threading.enumerate() if t.name == "url-guard-resolve"]


def _fresh_state(monkeypatch):
    monkeypatch.setattr(url_guard, "_in_flight", {})
    monkeypatch.setattr(url_guard, "_domain_tokens", {})
    monkeypatch.setattr(url_guard, "_scope_tokens", {})
    monkeypatch.setattr(url_guard, "_account_tokens", {})
    monkeypatch.setattr(url_guard, "_refused_at_cap", 0)
    monkeypatch.setattr(url_guard, "_refused_unlogged", 0)
    monkeypatch.setattr(url_guard, "_refusal_logged_at", None)


@pytest.fixture
def capped(monkeypatch):
    """Un seul fil de résolution à la fois, une table des résolutions en cours vide et des compteurs de refus à zéro ;
    les fils lancés par le test sont attendus avant de rendre l'état du module."""
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(url_guard, "_resolution_slots", slots)
    _fresh_state(monkeypatch)
    yield slots
    for thread in _resolution_threads():
        thread.join(5)


def _slot_free(slots):
    if slots.acquire(blocking=False):
        slots.release()
        return True
    return False


@pytest.fixture
def gated(monkeypatch):
    """Une résolution qui ne répond qu'à l'ouverture de `gated.gate` ; chaque appel est noté."""
    noted = SimpleNamespace(calls=[], gate=threading.Event())

    def getaddrinfo(host, port, *args, **kwargs):
        noted.calls.append((host, port))
        noted.gate.wait(5)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (PUBLIC, port))]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    yield noted
    noted.gate.set()


def test_le_plafond_est_une_constante_nommee():
    assert url_guard.MAX_RESOLUTION_THREADS == 256
    assert url_guard.MAX_RESOLUTIONS_PER_DOMAIN == 8


def test_place_rendue_apres_une_interruption_juste_apres_l_acquisition(monkeypatch):
    slots = threading.BoundedSemaphore(url_guard.MAX_RESOLUTION_THREADS)

    class Interrupted(dict):
        def __setitem__(self, key, value):
            raise KeyboardInterrupt

    tokens, scope_tokens = Interrupted(), {}
    _fresh_state(monkeypatch)
    resolution = url_guard._Resolution(("a.example.com", 443), "example.com", slots, tokens,
                                       scope="org", scope_tokens=scope_tokens)
    with url_guard._in_flight_lock:
        with pytest.raises(KeyboardInterrupt):
            resolution.take()
    resolution.give_back()
    resolution.give_back()  # idempotent : rien n'est rendu deux fois
    assert dict(tokens) == {} and scope_tokens == {} and not url_guard._in_flight
    for _ in range(url_guard.MAX_RESOLUTION_THREADS):  # la place est revenue : le plafond est de nouveau plein
        assert slots.acquire(blocking=False)
    assert not slots.acquire(blocking=False)


def test_rien_a_rendre_si_rien_n_a_ete_pris():
    slots = threading.BoundedSemaphore(1)
    assert slots.acquire(blocking=False)
    resolution = url_guard._Resolution(("b.example.com", 443), "example.com", slots, {})
    assert resolution.take() is not None  # refusé : plafond atteint, rien de pris
    resolution.give_back()  # ne doit pas relâcher le jeton d'autrui (BoundedSemaphore lèverait)
    assert not slots.acquire(blocking=False)


def test_plafond_atteint_refus_immediat_sans_fil(monkeypatch, capped):
    calls = []
    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda *a, **k: calls.append(a) or [])
    assert capped.acquire(blocking=False)  # le seul jeton est pris
    try:
        before = len(_resolution_threads())
        started = time.monotonic()
        with pytest.raises(ValueError) as refused:
            url_guard.public_addresses(NAME, 443)
        assert str(refused.value) == url_guard.REFUSED_HOST
        with pytest.raises(url_guard.PinRefused) as refused:
            url_guard.pinned_session().get(f"https://{NAME}/doc", timeout=5)
        assert str(refused.value) == url_guard.REFUSED_HOST
        assert time.monotonic() - started < 1
        assert calls == [] and len(_resolution_threads()) == before and url_guard._in_flight == {}
    finally:
        capped.release()


def _cap_warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.name == url_guard.__name__ and r.levelno == logging.WARNING]


def test_un_refus_au_plafond_est_compte_dans_le_journal_sans_l_hote(monkeypatch, capped, caplog):
    caplog.set_level(logging.WARNING, logger=url_guard.__name__)
    assert capped.acquire(blocking=False)
    try:
        with pytest.raises(ValueError):
            url_guard.public_addresses(NAME, 443)
    finally:
        capped.release()
    warnings = _cap_warnings(caplog)
    assert len(warnings) == 1 and warnings[0].endswith("refused at a cap: 1; grouped into this line since the previous "
                                                       "one: 0)")
    assert NAME not in warnings[0]


def test_l_avertissement_de_refus_est_limite_a_une_ligne_par_seconde(monkeypatch, capped, caplog):
    """Les refus entre deux lignes n'ont pas de ligne à eux : la suivante les compte."""
    caplog.set_level(logging.WARNING, logger=url_guard.__name__)
    clock = _Clock()
    monkeypatch.setattr(url_guard, "_clock", clock)
    assert capped.acquire(blocking=False)
    lines = []
    try:
        for now in (1000.0, 1000.5, 1000.99, 1001.0, 1001.2, 1003.0):
            clock.now = now
            with pytest.raises(url_guard.PinRefused):
                url_guard._resolve_within(NAME, 443, 5)
            lines.append(len(_cap_warnings(caplog)))
    finally:
        capped.release()
    assert lines == [1, 1, 1, 2, 2, 3]
    assert [w.split("refused at a cap: ", 1)[1] for w in _cap_warnings(caplog)] == [
        "1; grouped into this line since the previous one: 0)",
        "4; grouped into this line since the previous one: 2)",
        "6; grouped into this line since the previous one: 1)",
    ]
    assert url_guard._refused_at_cap == 6 and url_guard._refused_unlogged == 0


def test_le_refus_est_journalise_et_le_fil_lance_hors_du_verrou(monkeypatch, capped, gated, caplog):
    """Un verrou tenu pendant l'appel au journal ou au lancement du fil se voit : `locked()` est noté à ce moment."""
    seen = {}

    class Noting(logging.Handler):
        def emit(self, record):
            seen.setdefault("log", []).append(url_guard._in_flight_lock.locked())

    class NotingThread(threading.Thread):
        def start(self):
            seen.setdefault("start", []).append(url_guard._in_flight_lock.locked())
            super().start()

    handler = Noting(logging.WARNING)
    url_guard._log.addHandler(handler)
    monkeypatch.setattr(url_guard.threading, "Thread", NotingThread)
    try:
        with pytest.raises(TimeoutError):
            url_guard._resolve_within(NAME, 443, 0.01)  # prend le seul jeton, le fil reste en vie
        with pytest.raises(url_guard.PinRefused):
            url_guard._resolve_within(NAME, 8443, 5)  # refusé au plafond
    finally:
        url_guard._log.removeHandler(handler)
        gated.gate.set()
    assert seen == {"start": [False], "log": [False]}


class _Interrupted(BaseException):
    """Une interruption asynchrone (comme `KeyboardInterrupt`), qui n'est pas une `Exception`."""


def test_le_jeton_n_est_pas_rendu_deux_fois_quand_start_leve(monkeypatch, capped):
    class FailingStart(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda *a, **k: pytest.fail("no resolution"))
    with monkeypatch.context() as patched:
        patched.setattr(url_guard.threading, "Thread", FailingStart)
        for _ in range(2):  # un seul jeton : un double rendu lèverait ValueError (BoundedSemaphore)
            with pytest.raises(RuntimeError):
                url_guard._resolve_within(NAME, 443, 5)
    assert _slot_free(capped) and url_guard._domain_tokens == {} and url_guard._in_flight == {}


def test_le_jeton_n_est_pas_rendu_deux_fois_quand_une_interruption_suit_le_demarrage(monkeypatch, capped, gated):
    errors = []
    monkeypatch.setattr(threading, "excepthook", errors.append)

    class InterruptedAfterStart(threading.Thread):
        def start(self):
            super().start()
            raise _Interrupted()

    with monkeypatch.context() as patched:
        patched.setattr(url_guard.threading, "Thread", InterruptedAfterStart)
        with pytest.raises(_Interrupted):
            url_guard._resolve_within(NAME, 443, 5)
    # Le fil a démarré : c'est lui, et lui seul, qui rend la place et le jeton.
    domain = url_guard._domain_key(NAME)
    assert not _slot_free(capped) and url_guard._domain_tokens == {domain: 1} and (NAME, 443) in url_guard._in_flight
    gated.gate.set()
    for thread in _resolution_threads():
        thread.join(5)
    assert errors == []
    assert _slot_free(capped) and url_guard._domain_tokens == {} and url_guard._in_flight == {}


def test_rendre_deux_fois_ne_rend_qu_une_fois(capped):
    resolution = url_guard._Resolution((NAME, 443), "example.test", capped, url_guard._domain_tokens)
    with url_guard._in_flight_lock:
        assert resolution.take() is None
    resolution.give_back()
    resolution.give_back()
    assert _slot_free(capped) and url_guard._domain_tokens == {} and url_guard._in_flight == {}


@pytest.mark.parametrize("answer", [OSError("name or service not known"), [PUBLIC]])
def test_le_jeton_est_rendu_quand_le_fil_se_termine(monkeypatch, capped, answer):
    def getaddrinfo(host, port, *args, **kwargs):
        if isinstance(answer, Exception):
            raise answer
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (a, port)) for a in answer]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    for _ in range(2):  # un seul jeton : la seconde résolution n'est possible que s'il a été rendu
        if isinstance(answer, Exception):
            with pytest.raises(ValueError, match="non-public"):
                url_guard.public_addresses(NAME, 443)
        else:
            assert url_guard.public_addresses(NAME, 443) == [PUBLIC]
    assert _slot_free(capped) and url_guard._in_flight == {}


def test_le_jeton_est_rendu_par_le_fil_apres_le_delai_de_l_appelant(capped, gated):
    with pytest.raises(TimeoutError):
        url_guard._resolve_within(NAME, 443, 0.05)
    # L'appelant est parti ; le fil vit encore et garde son jeton.
    assert not _slot_free(capped) and (NAME, 443) in url_guard._in_flight
    gated.gate.set()
    for thread in _resolution_threads():
        thread.join(5)
    assert _slot_free(capped) and url_guard._in_flight == {}


def test_un_second_appelant_attend_la_resolution_en_cours_avec_son_propre_delai(capped, gated):
    with pytest.raises(TimeoutError):
        url_guard._resolve_within(NAME, 443, 0.01)
    # Même (hôte, port) : rattaché à la résolution en cours (pas de jeton pris, donc pas de refus), son délai à lui.
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        url_guard._resolve_within(NAME, 443, 0.2)
    assert 0.15 <= time.monotonic() - started < 2
    # Autre port : une autre résolution, refusée au plafond.
    with pytest.raises(url_guard.PinRefused):
        url_guard._resolve_within(NAME, 8443, 5)
    assert gated.calls == [(NAME, 443)]


def test_les_appelants_d_une_meme_paire_partagent_le_resultat(monkeypatch, capped, gated):
    waiting, first = [], threading.Event()
    original = url_guard._Resolution.wait

    def wait(self, seconds):
        waiting.append(self)
        first.set()
        if len(waiting) == 2:
            gated.gate.set()  # la résolution ne répond qu'une fois le second appelant rattaché
        return original(self, seconds)

    monkeypatch.setattr(url_guard._Resolution, "wait", wait)
    results = {}
    other = threading.Thread(target=lambda: results.setdefault("a", url_guard._resolve_within(NAME, 443, 5)))
    other.start()
    assert first.wait(5)
    assert url_guard._resolve_within(NAME, 443, 5) == [PUBLIC]
    other.join(5)
    assert results == {"a": [PUBLIC]}
    assert gated.calls == [(NAME, 443)] and waiting[0] is waiting[1]
    assert _slot_free(capped) and url_guard._in_flight == {}


@pytest.mark.parametrize("host, key", [("a.b.Example.COM.", "example.com"), ("example.com", "example.com"),
                                       ("localhost", "localhost"), ("co.uk", "co.uk")])
def test_la_cle_du_sous_plafond_est_le_domaine_enregistrable(host, key):
    assert url_guard._domain_key(host) == key


def test_les_noms_d_un_meme_domaine_enregistrable_partagent_un_seau():
    assert url_guard._domain_key("a.example.co.uk") == url_guard._domain_key("b.example.co.uk") == "example.co.uk"


@pytest.mark.parametrize("one, other", [("x.co.uk", "y.co.uk"), ("app-one.herokuapp.com", "app-two.herokuapp.com"),
                                        ("one.github.io", "two.github.io")])
def test_deux_noms_sous_un_suffixe_public_ont_chacun_leur_seau(one, other):
    """La section privée de la liste compte : `herokuapp.com`, `github.io` sont des suffixes."""
    assert url_guard._domain_key(one) == one and url_guard._domain_key(other) == other


@pytest.mark.parametrize("host", ["93.184.216.34", "2001:db8::1", "fe80::1%eth0"])
def test_une_ip_litterale_n_a_pas_de_cle(host):
    assert url_guard._domain_key(host) is None


_SANS_RESEAU_NI_ECRITURE = textwrap.dedent("""
    import os, socket, sys, urllib.request

    sys.dont_write_bytecode = True  # le cache de bytecode de l'interpréteur n'est pas celui de la garde
    # Le transport (ssl, requests, urllib3) est chargé avant la coupure : ssl sous-classe socket.socket et urllib3
    # sonde IPv6 en local à son import. Ce qui est jugé ensuite : l'import de la garde et de la liste des suffixes, la
    # lecture de la liste et le calcul des clés.
    import ssl, requests, urllib3
    assert "publicsuffixlist" not in sys.modules and "oto.tools.common.url_guard" not in sys.modules
    seen = []

    def refused(*args, **kwargs):
        seen.append("network")
        raise OSError("network refused by the test")

    socket.socket = refused
    socket.create_connection = refused
    socket.getaddrinfo = refused
    urllib.request.urlopen = refused
    WRITE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    def hook(event, args):
        if event == "open":
            path, mode, flags = (tuple(args) + (None, None))[:3]
            if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (isinstance(flags, int) and flags & WRITE):
                seen.append(f"write {path}")
        elif event in ("socket.__new__", "socket.connect", "socket.getaddrinfo", "urllib.Request"):
            seen.append(event)

    sys.addaudithook(hook)
    from oto.tools.common import url_guard
    keys = [url_guard._domain_key(n) for n in ("a.example.co.uk", "app.herokuapp.com", "93.184.216.34")]
    print(repr((keys, seen)))
""")


def test_la_liste_des_suffixes_ne_part_pas_sur_le_reseau_et_n_ecrit_rien():
    """Import de la garde et de la liste compris, dans un processus neuf : aucune socket, aucune requête, aucune
    ouverture en écriture."""
    done = subprocess.run([sys.executable, "-c", _SANS_RESEAU_NI_ECRITURE], capture_output=True, text=True,
                          timeout=60, cwd=str(pathlib.Path(url_guard.__file__).parents[3]))
    assert done.returncode == 0, done.stderr
    keys, seen = ast.literal_eval(done.stdout.strip().splitlines()[-1])
    assert keys == ["example.co.uk", "app.herokuapp.com", None]
    assert seen == []


@pytest.mark.parametrize("host, address", [("93.184.216.34", "93.184.216.34"), ("2001:db8::1", "2001:db8::1"),
                                           ("fe80::1%eth0", "fe80::1")])
def test_une_ip_litterale_ne_passe_pas_par_la_resolution(monkeypatch, capped, host, address):
    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda *a, **k: pytest.fail("no resolution"))
    before = len(_resolution_threads())
    assert url_guard._resolve_within(host, 443, 5) == [address]
    assert len(_resolution_threads()) == before and url_guard._domain_tokens == {}


def test_un_domaine_sature_ne_bloque_pas_un_autre_domaine(monkeypatch, caplog):
    caplog.set_level(logging.WARNING, logger=url_guard.__name__)
    slots = threading.BoundedSemaphore(4)
    monkeypatch.setattr(url_guard, "_resolution_slots", slots)
    _fresh_state(monkeypatch)
    monkeypatch.setattr(url_guard, "MAX_RESOLUTIONS_PER_DOMAIN", 2)
    gate, calls = threading.Event(), []

    def getaddrinfo(host, port, *args, **kwargs):
        calls.append(host)
        if host.endswith("slow.example"):
            gate.wait(5)  # le DNS de ce domaine ne répond pas
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (PUBLIC, port))]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    try:
        for name in ("a.slow.example", "b.slow.example"):
            with pytest.raises(TimeoutError):
                url_guard._resolve_within(name, 443, 0.01)
        assert url_guard._domain_tokens == {"slow.example": 2}
        # Le domaine est saturé, quelle que soit la casse : refus immédiat, sans résolution, au message uniforme.
        for name in ("c.slow.example", "D.SLOW.EXAMPLE"):
            with pytest.raises(url_guard.PinRefused) as refused:
                url_guard._resolve_within(name, 443, 5)
            assert str(refused.value) == url_guard.REFUSED_HOST
        assert calls == ["a.slow.example", "b.slow.example"]
        # Un autre domaine passe : il reste des jetons globaux.
        assert url_guard._resolve_within("api.other.example", 443, 5) == [PUBLIC]
        assert url_guard.public_addresses("www.other.example", 443) == [PUBLIC]
    finally:
        gate.set()
        for thread in _resolution_threads():
            thread.join(5)
    assert url_guard._domain_tokens == {} and _slot_free(slots) and url_guard._in_flight == {}
    # Deux refus dans la même seconde : une ligne, le second compté dans la suivante.
    warnings = [r.getMessage() for r in caplog.records if r.name == url_guard.__name__]
    assert len(warnings) == 1 and "per-domain sub-cap" in warnings[0] and "slow" not in warnings[0]
    assert url_guard._refused_at_cap == 2 and url_guard._refused_unlogged == 1


# --- Quota de résolutions par org, clé posée par l'hôte -------------------------------------------------------------


def test_le_quota_par_org_est_une_constante_nommee():
    assert url_guard.MAX_RESOLUTIONS_PER_SCOPE == 16
    assert url_guard.RESOLUTION_SCOPE.get() is None


@pytest.mark.parametrize("key, error", [("", ValueError), (None, TypeError), (12, TypeError), (b"org", TypeError)])
def test_le_gestionnaire_refuse_une_cle_vide_ou_qui_n_est_pas_une_chaine(key, error):
    with pytest.raises(error):
        with url_guard.resolution_scope(key):
            pytest.fail("the block does not run")
    assert url_guard.RESOLUTION_SCOPE.get() is None


def test_la_sortie_du_gestionnaire_restaure_la_cle_precedente():
    with url_guard.resolution_scope("org-a"):
        assert url_guard.RESOLUTION_SCOPE.get() == "org-a"
        with url_guard.resolution_scope("org-b"):
            assert url_guard.RESOLUTION_SCOPE.get() == "org-b"
        assert url_guard.RESOLUTION_SCOPE.get() == "org-a"
        with pytest.raises(RuntimeError):
            with url_guard.resolution_scope("org-c"):
                raise RuntimeError("the tool failed")
        assert url_guard.RESOLUTION_SCOPE.get() == "org-a"
    assert url_guard.RESOLUTION_SCOPE.get() is None


@pytest.fixture
def scoped(monkeypatch):
    """Un quota par org de 2, des places et un sous-plafond par domaine assez larges pour ne pas jouer ; une résolution
    lente pour les noms de `slow.example` (jusqu'à l'ouverture de `scoped.gate`), immédiate pour les autres."""
    monkeypatch.setattr(url_guard, "_resolution_slots", threading.BoundedSemaphore(8))
    _fresh_state(monkeypatch)
    monkeypatch.setattr(url_guard, "MAX_RESOLUTIONS_PER_SCOPE", 2)
    noted = SimpleNamespace(calls=[], gate=threading.Event(), fail=False)

    def getaddrinfo(host, port, *args, **kwargs):
        noted.calls.append(host)
        if host.endswith("slow.example"):
            noted.gate.wait(5)
        if noted.fail:
            raise OSError("name or service not known")
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (PUBLIC, port))]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    yield noted
    noted.gate.set()
    for thread in _resolution_threads():
        thread.join(5)


def _ends(gate):
    gate.set()
    for thread in _resolution_threads():
        thread.join(5)


def test_une_cle_saturee_ne_bloque_ni_une_autre_cle_ni_les_appels_sans_cle(scoped, caplog):
    caplog.set_level(logging.WARNING, logger=url_guard.__name__)
    with url_guard.resolution_scope("org-a"):
        for name in ("a.slow.example", "b.slow.example"):
            with pytest.raises(TimeoutError):
                url_guard._resolve_within(name, 443, 0.01)
        assert url_guard._scope_tokens == {"org-a": 2}
        # La clé est pleine : refus immédiat, sans résolution, au message uniforme, quel que soit le domaine.
        started = time.monotonic()
        for name in ("c.slow.example", "api.other.example"):
            with pytest.raises(url_guard.PinRefused) as refused:
                url_guard._resolve_within(name, 443, 5)
            assert str(refused.value) == url_guard.REFUSED_HOST
        with pytest.raises(ValueError) as refused:
            url_guard.public_addresses("www.other.example", 443)
        assert str(refused.value) == url_guard.REFUSED_HOST
        assert time.monotonic() - started < 1
    assert scoped.calls == ["a.slow.example", "b.slow.example"]
    # Une autre clé, et un appel sans clé, passent.
    with url_guard.resolution_scope("org-b"):
        assert url_guard._resolve_within("api.other.example", 443, 5) == [PUBLIC]
    assert url_guard._resolve_within("www.other.example", 443, 5) == [PUBLIC]
    assert url_guard.public_addresses("third.other.example", 443) == [PUBLIC]
    assert url_guard._scope_tokens == {"org-a": 2}
    _ends(scoped.gate)
    assert url_guard._scope_tokens == {} and url_guard._domain_tokens == {} and url_guard._in_flight == {}


def test_le_refus_au_quota_par_org_est_compte_sans_la_cle_ni_l_hote(scoped, caplog):
    caplog.set_level(logging.WARNING, logger=url_guard.__name__)
    with url_guard.resolution_scope("org-a"):
        for name in ("a.slow.example", "b.slow.example"):
            with pytest.raises(TimeoutError):
                url_guard._resolve_within(name, 443, 0.01)
        for _ in range(3):
            with pytest.raises(url_guard.PinRefused):
                url_guard._resolve_within("c.slow.example", 443, 5)
    warnings = _cap_warnings(caplog)
    assert len(warnings) == 1 and "per-scope quota" in warnings[0]
    assert "org-a" not in warnings[0] and "slow" not in warnings[0]
    assert url_guard._refused_at_cap == 3 and url_guard._refused_unlogged == 2


def test_le_jeton_de_la_cle_est_rendu_par_le_fil_apres_le_delai_de_l_appelant(scoped):
    with url_guard.resolution_scope("org-a"):
        with pytest.raises(TimeoutError):
            url_guard._resolve_within("a.slow.example", 443, 0.01)
    # L'appelant est sorti du bloc ; le fil vit encore et garde le jeton de la clé.
    assert url_guard._scope_tokens == {"org-a": 1}
    _ends(scoped.gate)
    assert url_guard._scope_tokens == {}


def test_le_jeton_de_la_cle_est_rendu_quand_la_resolution_echoue(scoped):
    scoped.fail = True
    with url_guard.resolution_scope("org-a"):
        for _ in range(3):  # quota de 2 : la troisième n'est possible que si les jetons ont été rendus
            with pytest.raises(ValueError, match="non-public"):
                url_guard.public_addresses("www.other.example", 443)
    assert url_guard._scope_tokens == {} and url_guard._in_flight == {}


def test_le_jeton_de_la_cle_est_rendu_quand_start_leve(monkeypatch, scoped):
    class FailingStart(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patched, url_guard.resolution_scope("org-a"):
        patched.setattr(url_guard.threading, "Thread", FailingStart)
        with pytest.raises(RuntimeError):
            url_guard._resolve_within("www.other.example", 443, 5)
    assert url_guard._scope_tokens == {} and scoped.calls == []


def test_rendre_deux_fois_ne_rend_qu_un_jeton_de_la_cle(scoped):
    slots = threading.BoundedSemaphore(1)
    tokens, scope_tokens = {}, {"org-a": 1}
    resolution = url_guard._Resolution((NAME, 443), "example.test", slots, tokens, scope="org-a",
                                       scope_tokens=scope_tokens)
    with url_guard._in_flight_lock:
        assert resolution.take() is None
    assert scope_tokens == {"org-a": 2}
    resolution.give_back()
    resolution.give_back()
    assert scope_tokens == {"org-a": 1} and tokens == {} and _slot_free(slots)


def test_une_resolution_sous_une_cle_exige_la_table_des_jetons():
    with pytest.raises(ValueError):
        url_guard._Resolution((NAME, 443), "example.test", threading.BoundedSemaphore(1), {}, scope="org-a")


def test_la_cle_suit_les_taches_asyncio(scoped):
    seen = {}

    async def tool(name):
        seen[name] = url_guard.RESOLUTION_SCOPE.get()
        with pytest.raises(TimeoutError):
            await asyncio.to_thread(url_guard._resolve_within, f"{name}.slow.example", 443, 0.01)

    async def main():
        with url_guard.resolution_scope("org-a"):
            inherits = asyncio.create_task(tool("a"))
        outside = asyncio.create_task(tool("b"))
        await asyncio.gather(inherits, outside)

    asyncio.run(main())
    assert seen == {"a": "org-a", "b": None}
    assert url_guard._scope_tokens == {"org-a": 1}
    _ends(scoped.gate)
    assert url_guard._scope_tokens == {}


def test_un_fil_lance_a_la_main_recoit_la_cle_par_copy_context(scoped):
    seen = []

    def work():
        seen.append(url_guard.RESOLUTION_SCOPE.get())

    with url_guard.resolution_scope("org-a"):
        bare = threading.Thread(target=work)
        copied = threading.Thread(target=contextvars.copy_context().run, args=(work,))
    for thread in (bare, copied):
        thread.start()
        thread.join(5)
    assert seen == [None, "org-a"]


# --- Quota de résolutions par compte, clé posée par l'hôte ----------------------------------------------------------


def test_le_quota_par_compte_est_une_constante_nommee():
    assert url_guard.MAX_RESOLUTIONS_PER_ACCOUNT == 32
    assert url_guard.MAX_RESOLUTION_THREADS // url_guard.MAX_RESOLUTIONS_PER_ACCOUNT == 8
    assert url_guard.RESOLUTION_ACCOUNT.get() is None


@pytest.mark.parametrize("account, error", [("", ValueError), (None, TypeError), (12, TypeError),
                                            (b"acc", TypeError), (object(), TypeError)])
def test_le_gestionnaire_refuse_une_cle_de_compte_vide_ou_qui_n_est_pas_une_chaine(account, error):
    with pytest.raises(error):
        with url_guard.resolution_scope("org-a", account=account):
            pytest.fail("the block does not run")
    assert url_guard.RESOLUTION_SCOPE.get() is None and url_guard.RESOLUTION_ACCOUNT.get() is None


def _keys():
    return url_guard.RESOLUTION_SCOPE.get(), url_guard.RESOLUTION_ACCOUNT.get()


def test_la_sortie_du_gestionnaire_restaure_la_cle_de_compte_precedente():
    keys = _keys
    with url_guard.resolution_scope("org-a", account="acc-1"):
        assert keys() == ("org-a", "acc-1")
        with url_guard.resolution_scope("org-b", account="acc-2"):  # remplacement
            assert keys() == ("org-b", "acc-2")
        assert keys() == ("org-a", "acc-1")
        with url_guard.resolution_scope("org-c", account=url_guard.NO_ACCOUNT):  # retrait
            assert keys() == ("org-c", None)
        assert keys() == ("org-a", "acc-1")
        with pytest.raises(RuntimeError):
            with url_guard.resolution_scope("org-d", account="acc-3"):
                raise RuntimeError("the tool failed")
        assert keys() == ("org-a", "acc-1")
    assert keys() == (None, None)


def test_un_bloc_imbrique_sans_compte_herite_du_compte_en_place():
    with url_guard.resolution_scope("org-a", account="acc-1"):
        with url_guard.resolution_scope("org-b"):
            assert _keys() == ("org-b", "acc-1")
            with url_guard.resolution_scope("org-c", account=url_guard.NO_ACCOUNT):
                assert _keys() == ("org-c", None)
                with url_guard.resolution_scope("org-d"):  # hérite de l'absence de compte en place
                    assert _keys() == ("org-d", None)
                assert _keys() == ("org-c", None)
            assert _keys() == ("org-b", "acc-1")
            with url_guard.resolution_scope("org-e", account="acc-2"):
                with url_guard.resolution_scope("org-f"):
                    assert _keys() == ("org-f", "acc-2")
            assert _keys() == ("org-b", "acc-1")
        assert _keys() == ("org-a", "acc-1")
    with url_guard.resolution_scope("org-a"):  # aucun compte en place : aucun hérité
        assert _keys() == ("org-a", None)
    assert _keys() == (None, None)


def test_no_account_est_une_sentinelle_unique_au_repr_lisible():
    assert repr(url_guard.NO_ACCOUNT) == "url_guard.NO_ACCOUNT"
    assert type(url_guard.NO_ACCOUNT)() is url_guard.NO_ACCOUNT
    assert not isinstance(url_guard.NO_ACCOUNT, str) and url_guard.NO_ACCOUNT is not None


@pytest.fixture
def accounted(monkeypatch, scoped):
    """Le montage de `scoped` (quota par org de 2), un quota par compte de 3 et des places pour tous ; chaque refus a
    sa ligne d'avertissement."""
    monkeypatch.setattr(url_guard, "_resolution_slots", threading.BoundedSemaphore(16))
    monkeypatch.setattr(url_guard, "MAX_RESOLUTIONS_PER_ACCOUNT", 3)
    monkeypatch.setattr(url_guard, "REFUSAL_LOG_INTERVAL", 0.0)
    return scoped


def _slow(names, *, org, account=None):
    """Une résolution lente par nom, sous la clé `org` et la clé de compte `account` : chacune garde ses jetons."""
    with url_guard.resolution_scope(org, account=account):
        for name in names:
            with pytest.raises(TimeoutError):
                url_guard._resolve_within(name, 443, 0.01)


def test_un_compte_sature_ne_bloque_ni_un_autre_compte_ni_les_appels_sans_compte(accounted, caplog):
    caplog.set_level(logging.WARNING, logger=url_guard.__name__)
    _slow(["a.slow.example", "b.slow.example"], org="org-a", account="acc-1")
    _slow(["c.slow.example"], org="org-b", account="acc-1")
    assert url_guard._account_tokens == {"acc-1": 3}
    # Le compte est plein, même dans une org qui a encore de la place : refus immédiat, sans résolution.
    started = time.monotonic()
    with url_guard.resolution_scope("org-c", account="acc-1"):
        for name in ("d.slow.example", "api.other.example"):
            with pytest.raises(url_guard.PinRefused) as refused:
                url_guard._resolve_within(name, 443, 5)
            assert str(refused.value) == url_guard.REFUSED_HOST
        with pytest.raises(url_guard.PinRefused):
            url_guard.resolve_bounded("www.other.example", 443, 5)
    assert time.monotonic() - started < 1
    assert accounted.calls == ["a.slow.example", "b.slow.example", "c.slow.example"]
    # Un autre compte, la même org sans compte, et un appel sans clé passent.
    with url_guard.resolution_scope("org-c", account="acc-2"):
        assert url_guard._resolve_within("api.other.example", 443, 5) == [PUBLIC]
    with url_guard.resolution_scope("org-c"):
        assert url_guard._resolve_within("www.other.example", 443, 5) == [PUBLIC]
    assert url_guard.public_addresses("third.other.example", 443) == [PUBLIC]
    assert url_guard._account_tokens == {"acc-1": 3}
    warnings = _cap_warnings(caplog)
    assert len(warnings) == 3 and all("per-account quota" in w for w in warnings)
    assert not any("acc-1" in w or "org-c" in w or "other" in w for w in warnings)
    _ends(accounted.gate)
    assert url_guard._account_tokens == {} and url_guard._scope_tokens == {} and url_guard._in_flight == {}


def test_les_quotas_par_org_et_par_compte_s_appliquent_ensemble(accounted, caplog):
    caplog.set_level(logging.WARNING, logger=url_guard.__name__)
    _slow(["a.slow.example", "b.slow.example"], org="org-a", account="acc-1")
    # L'org est pleine, le compte a encore une place : le quota par org refuse.
    with url_guard.resolution_scope("org-a", account="acc-1"), pytest.raises(url_guard.PinRefused):
        url_guard._resolve_within("c.slow.example", 443, 5)
    _slow(["c.slow.example"], org="org-b", account="acc-1")
    # L'org a encore une place, le compte est plein : le quota par compte refuse.
    with url_guard.resolution_scope("org-b", account="acc-1"), pytest.raises(url_guard.PinRefused):
        url_guard._resolve_within("d.slow.example", 443, 5)
    assert url_guard._scope_tokens == {"org-a": 2, "org-b": 1} and url_guard._account_tokens == {"acc-1": 3}
    warnings = _cap_warnings(caplog)
    assert len(warnings) == 2 and "per-scope quota" in warnings[0] and "per-account quota" in warnings[1]
    _ends(accounted.gate)
    assert url_guard._account_tokens == {} and url_guard._scope_tokens == {} and url_guard._domain_tokens == {}


def test_le_quota_par_compte_s_applique_dans_un_bloc_imbrique_herite(accounted):
    with url_guard.resolution_scope("org-a", account="acc-1"):
        _slow(["a.slow.example", "b.slow.example"], org="org-a", account="acc-1")
        with url_guard.resolution_scope("org-b"):  # les capacités ouvrent leur propre bloc, sans compte
            with pytest.raises(TimeoutError):
                url_guard._resolve_within("c.slow.example", 443, 0.01)
            assert url_guard._account_tokens == {"acc-1": 3}
            with pytest.raises(url_guard.PinRefused):  # l'org a de la place, le compte hérité est plein
                url_guard._resolve_within("d.slow.example", 443, 5)
            with url_guard.resolution_scope("org-c", account=url_guard.NO_ACCOUNT):  # retiré : plus de quota de compte
                assert url_guard._resolve_within("api.other.example", 443, 5) == [PUBLIC]
    assert url_guard._scope_tokens == {"org-a": 2, "org-b": 1}
    _ends(accounted.gate)
    assert url_guard._account_tokens == {} and url_guard._scope_tokens == {}


def test_qui_se_rattache_a_une_resolution_en_cours_ne_prend_aucun_jeton_de_compte(monkeypatch, accounted):
    monkeypatch.setattr(url_guard, "MAX_RESOLUTIONS_PER_ACCOUNT", 1)
    _slow(["a.slow.example"], org="org-a", account="acc-1")
    # Le même (hôte, port), sous le même compte plein : l'appel attend la résolution en cours, sans refus.
    _slow(["a.slow.example"], org="org-b", account="acc-1")
    with url_guard.resolution_scope("org-b", account="acc-1"), pytest.raises(url_guard.PinRefused):
        url_guard._resolve_within("b.slow.example", 443, 5)
    assert accounted.calls == ["a.slow.example"] and url_guard._account_tokens == {"acc-1": 1}
    _ends(accounted.gate)
    assert url_guard._account_tokens == {}


class _InterruptedTable(dict):
    def __setitem__(self, key, value):
        raise KeyboardInterrupt


@pytest.mark.parametrize("interrupted", ["scope", "account"])
def test_aucun_jeton_de_compte_ne_fuit_apres_une_interruption_a_l_acquisition(monkeypatch, interrupted):
    """`scope` : l'interruption tombe juste après l'acquisition du jeton de compte (à l'écriture du jeton de la clé) ;
    `account` : à l'écriture du jeton de compte lui-même."""
    _fresh_state(monkeypatch)
    slots = threading.BoundedSemaphore(1)
    tokens = {}
    scope_tokens = _InterruptedTable() if interrupted == "scope" else {}
    account_tokens = _InterruptedTable() if interrupted == "account" else {}
    resolution = url_guard._Resolution(("a.example.com", 443), "example.com", slots, tokens, scope="org",
                                       scope_tokens=scope_tokens, account="acc", account_tokens=account_tokens)
    with url_guard._in_flight_lock:
        with pytest.raises(KeyboardInterrupt):
            resolution.take()
    assert dict(account_tokens) == ({"acc": 1} if interrupted == "scope" else {})
    resolution.give_back()
    resolution.give_back()  # idempotent : rien n'est rendu deux fois
    assert dict(account_tokens) == {} and dict(scope_tokens) == {} and tokens == {} and not url_guard._in_flight
    assert _slot_free(slots)


def test_rendre_deux_fois_ne_rend_qu_un_jeton_du_compte():
    slots = threading.BoundedSemaphore(1)
    account_tokens = {"acc": 1}
    resolution = url_guard._Resolution((NAME, 443), "example.test", slots, {}, account="acc",
                                       account_tokens=account_tokens)
    with url_guard._in_flight_lock:
        assert resolution.take() is None
    assert account_tokens == {"acc": 2}
    resolution.give_back()
    resolution.give_back()
    assert account_tokens == {"acc": 1} and _slot_free(slots)


def test_une_resolution_sous_une_cle_de_compte_exige_la_table_des_jetons():
    with pytest.raises(ValueError):
        url_guard._Resolution((NAME, 443), "example.test", threading.BoundedSemaphore(1), {}, account="acc")


def test_la_cle_de_compte_suit_asyncio_to_thread(accounted):
    seen = {}

    def in_thread(name):
        seen[name] = url_guard.RESOLUTION_ACCOUNT.get()
        return url_guard.resolve_bounded(f"{name}.slow.example", 443, 0.01)

    async def tool(name):
        with pytest.raises(TimeoutError):
            await asyncio.to_thread(in_thread, name)

    async def main():
        with url_guard.resolution_scope("org-a", account="acc-1"):
            await tool("a")
        await tool("b")

    asyncio.run(main())
    assert seen == {"a": "acc-1", "b": None}
    assert url_guard._account_tokens == {"acc-1": 1} and url_guard._scope_tokens == {"org-a": 1}
    _ends(accounted.gate)
    assert url_guard._account_tokens == {} and url_guard._scope_tokens == {}


# --- Résolution bornée publique -------------------------------------------------------------------------------------


def test_resolve_bounded_rend_une_adresse_privee_sans_la_refuser(monkeypatch, capped):
    def getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("fd00::1%eth0", port, 0, 0)),
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.0.0.5", port))]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    assert url_guard.resolve_bounded("intranet.example.test", 443, 5) == [(socket.AF_INET, "10.0.0.5"),
                                                                          (socket.AF_INET6, "fd00::1")]
    with pytest.raises(ValueError) as refused:  # la garde, elle, refuse le même nom
        url_guard.public_addresses("intranet.example.test", 443)
    assert str(refused.value) == url_guard.REFUSED_HOST
    assert url_guard.resolve_bounded("127.0.0.1", 8443, 5) == [(socket.AF_INET, "127.0.0.1")]
    assert url_guard._domain_tokens == {} and _slot_free(capped)


def test_resolve_bounded_refuse_quand_une_borne_est_pleine(monkeypatch, capped):
    calls = []
    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda *a, **k: calls.append(a) or [])
    assert capped.acquire(blocking=False)  # le seul jeton global est pris
    try:
        started = time.monotonic()
        with pytest.raises(url_guard.PinRefused) as refused:
            url_guard.resolve_bounded(NAME, 443, 5)
        assert str(refused.value) == url_guard.REFUSED_HOST
        assert time.monotonic() - started < 1 and calls == [] and url_guard._in_flight == {}
    finally:
        capped.release()


@pytest.mark.parametrize("host, port, seconds, error", [
    ("", 443, 5, ValueError), (None, 443, 5, TypeError), (b"h.example", 443, 5, TypeError),
    ("h.example", 0, 5, ValueError), ("h.example", 65536, 5, ValueError), ("h.example", -1, 5, ValueError),
    ("h.example", True, 5, TypeError), ("h.example", "443", 5, TypeError), ("h.example", 443.0, 5, TypeError),
    ("h.example", 443, 0, ValueError), ("h.example", 443, -1, ValueError), ("h.example", 443, float("nan"), ValueError),
    ("h.example", 443, float("inf"), ValueError), ("h.example", 443, "5", TypeError),
    ("h.example", 443, True, TypeError),
])
def test_resolve_bounded_controle_ses_arguments(monkeypatch, host, port, seconds, error):
    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda *a, **k: pytest.fail("no resolution"))
    with pytest.raises(error):
        url_guard.resolve_bounded(host, port, seconds)


def test_resolve_bounded_accepte_les_bornes_du_port(monkeypatch, capped):
    monkeypatch.setattr(url_guard.socket, "getaddrinfo", lambda host, port, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (PUBLIC, port))])
    for port in (1, 65535):
        assert url_guard.resolve_bounded(NAME, port, 0.5) == [(socket.AF_INET, PUBLIC)]
