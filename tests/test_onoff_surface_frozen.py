"""La surface de `OnoffClient` est un CONTRAT, pas un détail.

Un consommateur épingle la lib par tag et importe `oto.tools.onoff` : renommer une méthode, changer un défaut ou déplacer
un symbole casse un consommateur au bump du pin, loin d'ici. Ce test fige les membres AVEC leurs signatures, les noms
importables et la correspondance entre les fonctions de la description et les méthodes du client : toute méthode
publique est une fonction décrite.

⚠️ Ce test échoue si tu ajoutes une méthode : c'est voulu — mets à jour la constante EN CONNAISSANCE DE CAUSE, jamais
par réflexe pour faire passer le vert.
"""
import inspect
import pathlib

import yaml

import oto.tools.onoff as pkg
import oto.tools.onoff.client as mod

ROOT = pathlib.Path(__file__).resolve().parent.parent
DESCRIPTION = ROOT / "connectors" / "onoff" / "connector.yaml"

EXPECTED_MEMBERS = {
    '_call': "(self, method: 'str', path: 'str', *, query: 'Optional[Dict[str, Any]]' = None, body: 'Optional[Dict[str, Any]]' = None) -> 'Any'",
    '_contact_body': "(member_id, phone_numbers, first_name, last_name, email, company_name, *, company_may_be_empty: 'bool') -> 'dict'",
    'create_call_tag': "(self, tag_name: 'str', tag_color: 'str') -> 'Any'",
    'create_contact': "(self, member_id: 'str', phone_numbers: 'List[dict]', *, first_name: 'Optional[str]' = None, last_name: 'Optional[str]' = None, email: 'Optional[str]' = None, company_name: 'Optional[str]' = None) -> 'Any'",
    'get_call': "(self, call_id: 'str') -> 'Any'",
    'get_call_tag': "(self, tag_id: 'str') -> 'Any'",
    'get_contact': "(self, contact_id: 'str', member_id: 'str') -> 'Any'",
    'get_member': "(self, member_id: 'str') -> 'Any'",
    'get_number': "(self, number_id: 'str') -> 'Any'",
    'get_statistics': "(self, start_date: 'str', end_date: 'str', *, timezone: 'Optional[str]' = None) -> 'Any'",
    'list_call_tags': "(self) -> 'Any'",
    'list_calls': "(self, member_id: 'str', start_date: 'str', end_date: 'str', *, number_id: 'Optional[str]' = None, limit: 'Optional[int]' = None, offset: 'Optional[str]' = None) -> 'Any'",
    'list_contacts': "(self, member_id: 'str', *, search: 'Optional[str]' = None, limit: 'Optional[int]' = None, offset: 'Optional[str]' = None) -> 'Any'",
    'list_departments': "(self, limit: 'Optional[int]' = None, offset: 'Optional[str]' = None) -> 'Any'",
    'list_members': "(self, limit: 'Optional[int]' = None, offset: 'Optional[str]' = None) -> 'Any'",
    'list_messages': "(self, member_id: 'str', start_date: 'str', end_date: 'str', *, number_id: 'Optional[str]' = None, limit: 'Optional[int]' = None, offset: 'Optional[str]' = None) -> 'Any'",
    'list_numbers': "(self, status: 'str', *, member_id: 'Optional[str]' = None, country_code: 'Optional[str]' = None, limit: 'Optional[int]' = None, offset: 'Optional[str]' = None) -> 'Any'",
    'list_thread_messages': "(self, thread_id: 'str', member_id: 'str', *, limit: 'Optional[int]' = None, offset: 'Optional[str]' = None) -> 'Any'",
    'update_call_tag': "(self, tag_id: 'str', tag_name: 'str', tag_color: 'str', *, hidden: 'Optional[bool]' = None) -> 'Any'",
    'update_contact': "(self, contact_id: 'str', member_id: 'str', phone_numbers: 'List[dict]', *, first_name: 'Optional[str]' = None, last_name: 'Optional[str]' = None, email: 'Optional[str]' = None, company_name: 'Optional[str]' = None) -> 'Any'",
}


def _members():
    return {n: str(inspect.signature(getattr(mod.OnoffClient, n)))
            for n in dir(mod.OnoffClient)
            if not n.startswith("__") and callable(getattr(mod.OnoffClient, n))}


def _functions():
    return {f["name"]: f for f in yaml.safe_load(DESCRIPTION.read_text(encoding="utf-8"))["functions"]}


def test_membres_et_signatures_figes():
    assert _members() == EXPECTED_MEMBERS


def test_constructeur_fige():
    assert str(inspect.signature(mod.OnoffClient.__init__)) == "(self, api_key: 'Optional[str]' = None)"


def test_noms_importables():
    assert pkg.__all__ == ["OnoffClient", "OnoffUnreadable"]
    assert pkg.OnoffClient is mod.OnoffClient
    assert pkg.OnoffUnreadable is mod.OnoffUnreadable
    assert mod.__all__ == ["OnoffClient", "OnoffUnreadable", "BASE_URL"]
    assert mod.BASE_URL == "https://public-apigateway.onoffapp.net"


def test_une_fonction_decrite_est_une_methode_du_meme_nom():
    public = {n for n in EXPECTED_MEMBERS if not n.startswith("_")}
    assert set(_functions()) == public


def test_modules_sous_500_lignes():
    for path in (ROOT / "oto" / "tools" / "onoff").rglob("*.py"):
        assert len(path.read_text(encoding="utf-8").splitlines()) < 500, path.name
