"""Le transport épinglé de la garde commune (`oto.tools.common.url_guard.pinned_session`) et ses usages par défaut.

La résolution est simulée (`url_guard.socket.getaddrinfo`) et l'ouverture de la socket passe par `url_guard._open`,
remplacée ici pour noter l'adresse jointe puis se connecter à un petit serveur local : la requête suit le vrai chemin de
`requests` et d'urllib3, sans réseau.
"""
from __future__ import annotations

import http.server
import socket
import ssl
import threading
from types import SimpleNamespace

import pytest
import requests
from requests.adapters import HTTPAdapter

from oto.connectors import files
from oto.connectors.custom_api import openapi
from oto.connectors.engine import run as engine_run
from oto.tools.common import url_guard
from oto.tools.inqom import client as inqom_client
from oto.tools.lemlist import client as lm
from oto.tools.threecx import ThreeCXClient
from oto.tools.threecx import auth as threecx_auth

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
    noted = SimpleNamespace(resolved=[], opened=[], answer=[PUBLIC])

    def getaddrinfo(host, port, *args, **kwargs):
        noted.resolved.append(host)
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                 (a, port)) for a in noted.answer]

    def open_(address, port, timeout, source_address, socket_options):
        noted.opened.append((address, port))
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)  # no resolution: `getaddrinfo` is the fake here
        sock.settimeout(timeout)
        sock.connect(server.server_address)
        return sock

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(url_guard, "_open", open_)
    return noted


def _url(server, path="/doc"):
    return f"http://{NAME}:{server.server_address[1]}{path}"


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
    with pytest.raises(ValueError, match="non-public"):
        url_guard.pinned_session().get(_url(server), timeout=5)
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
        url_guard.pinned_session().get(_url(server), timeout=5, proxies={"http": "http://proxy.invalid:3128"})
    assert server.seen == []


def test_https_garde_le_nom_pour_le_sni_et_le_certificat(monkeypatch, network):
    """La socket va à l'adresse vérifiée ; TLS est négocié pour le nom d'origine (SNI et vérification du certificat)."""
    seen = {}

    class _Stop(Exception):
        pass

    def wrap_socket(self, sock, *args, server_hostname=None, **kwargs):
        seen.update(server_hostname=server_hostname, check_hostname=self.check_hostname,
                    verify_mode=self.verify_mode)
        sock.close()
        raise _Stop

    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", wrap_socket)
    with pytest.raises(_Stop):
        url_guard.pinned_session().get(f"https://{NAME}/doc", timeout=5)
    assert network.opened == [(PUBLIC, 443)] and network.resolved == [NAME]
    assert seen == {"server_hostname": NAME, "check_hostname": True, "verify_mode": ssl.CERT_REQUIRED}


# --- Les usages : le transport épinglé par défaut, la session du consommateur sinon ------------------------------


class _Recorder:
    def __init__(self, response):
        self.response, self.calls = response, []

    def get(self, url, **kwargs):
        self.calls.append(url)
        return self.response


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


def test_read_url_passe_par_le_transport_epingle(monkeypatch, public_dns):
    made = _pinned(monkeypatch, openapi, _Doc())
    assert openapi.read_url("https://docs.example.test/openapi.json") == '{"openapi": "3.0.0"}'
    assert [m.calls for m in made] == [["https://docs.example.test/openapi.json"]]


def test_read_url_garde_la_session_fournie(monkeypatch, public_dns):
    made = _pinned(monkeypatch, openapi, _Doc())
    given = _Recorder(_Doc())
    openapi.read_url("https://docs.example.test/openapi.json", session=given)
    assert made == [] and given.calls == ["https://docs.example.test/openapi.json"]


def test_lemlist_transcription_par_le_transport_epingle(monkeypatch, public_dns):
    class _Transcript(_Doc):
        def iter_content(self, chunk_size):
            yield b'{"text": "Hello"}'

    made = _pinned(monkeypatch, lm, _Transcript())
    url = "https://files.example.test/t/act_1.json?X-Signature=abc"
    assert lm.LemlistClient(api_key="k").get_call_transcript(url) == {"text": "Hello"}
    assert [m.calls for m in made] == [[url]]


def _inqom(monkeypatch):
    client = inqom_client.InqomClient(client_id="i", client_secret="s", username="u", password="p")
    monkeypatch.setattr(client, "get_accounting_document",
                        lambda d, doc: {"Id": doc, "Url": "https://store.example.test/f/55.pdf"})
    return client


class _Pdf(_Doc):
    headers = {"Content-Type": "application/pdf"}

    def iter_content(self, chunk_size):
        yield b"%PDF-1.7"


def test_inqom_document_par_le_transport_epingle(monkeypatch, public_dns):
    made = _pinned(monkeypatch, inqom_client, _Pdf())
    out = _inqom(monkeypatch).download_document(12, 55)
    assert out["content"] == b"%PDF-1.7"
    assert [m.calls for m in made] == [["https://store.example.test/f/55.pdf"]]


def test_inqom_document_par_la_session_fournie(monkeypatch, public_dns):
    made = _pinned(monkeypatch, inqom_client, _Pdf())
    given = _Recorder(_Pdf())
    _inqom(monkeypatch).download_document(12, 55, session=given)
    assert made == [] and given.calls == ["https://store.example.test/f/55.pdf"]


def test_fichier_sans_authentification_par_le_transport_epingle():
    """Le client n'a pas de transport du consommateur (l'adaptateur par défaut de requests) : téléchargement épinglé."""
    bare = files._bare(requests.Session(), "https://store.example.test/f.mp3")
    assert isinstance(bare.get_adapter("https://store.example.test/f.mp3"), url_guard.PinnedAdapter)
    assert bare.trust_env is False


def test_fichier_sans_authentification_garde_le_transport_du_consommateur():
    class _Consumer(HTTPAdapter):
        pass

    consumer = requests.Session()
    adapter = _Consumer()
    consumer.mount("https://", adapter)
    bare = files._bare(consumer, "https://store.example.test/f.mp3")
    assert bare.get_adapter("https://store.example.test/f.mp3") is adapter
    assert "Authorization" not in bare.headers


def test_moteur_sans_session_sur_le_transport_epingle():
    session = engine_run._session()
    assert isinstance(session.get_adapter("https://api.example.test/"), url_guard.PinnedAdapter)
    assert session.trust_env is False


def test_threecx_sans_session_sur_le_transport_epingle(monkeypatch):
    client = ThreeCXClient("https://pbx.example.test", username="u", password="p")
    assert isinstance(client.session.get_adapter("https://pbx.example.test/"), url_guard.PinnedAdapter)
    made = []
    monkeypatch.setattr(threecx_auth, "pinned_session", lambda: made.append(1) or SimpleNamespace(
        post=lambda url, **kw: SimpleNamespace(status_code=200, headers={}, json=lambda: {
            "Status": "AuthSuccess", "Token": {"access_token": "t", "expires_in": 3600}})))
    monkeypatch.setattr(url_guard.socket, "getaddrinfo",
                        lambda host, port, *a, **k: [(2, 1, 6, "", (PUBLIC, port))])
    threecx_auth._TOKEN_CACHE.clear()
    try:
        assert threecx_auth.get_access_token("https://pbx.example.test", key="k-pinned", username="u",
                                             password="p") == "t"
    finally:
        threecx_auth._TOKEN_CACHE.clear()
    assert made == [1]
