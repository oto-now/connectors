"""La surface de `WaalaxyClient` est un CONTRAT, pas un détail.

oto-backend épingle la lib par tag et importe `oto.tools.waalaxy` : renommer une méthode, changer un défaut ou
déplacer un symbole casse le backend au bump du pin, loin d'ici. Ce test fige les membres AVEC leurs signatures
(ceux des mixins `_api/*` compris) et les noms importables.

⚠️ Ce test échoue si tu ajoutes une méthode : c'est voulu — mets à jour la constante EN CONNAISSANCE DE CAUSE, jamais
par réflexe pour faire passer le vert.
"""
import inspect
import pathlib

import oto.tools.waalaxy as pkg
import oto.tools.waalaxy.client as mod

ROOT = pathlib.Path(__file__).resolve().parent.parent

EXPECTED_MEMBERS = {
    '_headers': "(self) -> 'Dict[str, str]'",
    '_request': "(self, method: 'str', path: 'str', *, json: 'Any' = None, params: 'Optional[Dict[str, Any]]' = None) -> 'Any'",
    'add_prospects': "(self, prospects: 'List[Dict[str, Any]]', prospect_list_id: 'str', *, origin: 'str' = 'oto', campaign_id: 'Optional[str]' = None, can_create_duplicates: 'Optional[bool]' = None, move_duplicates_to_other_list: 'Optional[bool]' = None, should_overwrite_custom_profile_data: 'Optional[bool]' = None, add_existing_prospect_in_campaign: 'Optional[bool]' = None) -> 'Dict[str, Any]'",
    'add_prospects_to_campaign': "(self, campaign_id: 'str', prospect_list_id: 'str', prospect_ids: 'List[str]') -> 'Any'",
    'archive_campaign': "(self, campaign_id: 'str') -> 'Any'",
    'build_add_prospects_body': "(prospects: 'List[Dict[str, Any]]', prospect_list_id: 'str', *, origin: 'str' = 'oto', campaign_id: 'Optional[str]' = None, can_create_duplicates: 'Optional[bool]' = None, move_duplicates_to_other_list: 'Optional[bool]' = None, should_overwrite_custom_profile_data: 'Optional[bool]' = None, add_existing_prospect_in_campaign: 'Optional[bool]' = None) -> 'Dict[str, Any]'",
    'build_create_campaign_body': "(name: 'str', sequence_template_id: 'str', steps: 'List[Dict[str, Any]]', *, prospect_list_id: 'Optional[str]' = None, prospect_ids: 'Optional[List[str]]' = None, color: 'Optional[str]' = None) -> 'Dict[str, Any]'",
    'build_delete_prospects_body': "(prospect_list_id: 'str', prospect_ids: 'List[str]', prospects_in_campaign: 'str') -> 'Dict[str, Any]'",
    'build_do_not_contact_body': "(prospect_list_id: 'str', prospect_ids: 'List[str]', prospects_in_campaign: 'str') -> 'Dict[str, Any]'",
    'build_import_body': "(kind: 'str', url: 'str', prospect_list_id: 'str', *, quantity: 'Optional[int]' = None, campaign_id: 'Optional[str]' = None, can_create_duplicates: 'Optional[bool]' = None, move_duplicates_to_other_list: 'Optional[bool]' = None) -> 'Dict[str, Any]'",
    'build_import_by_url_body': "(prospects: 'List[Dict[str, Any]]', prospect_list_id: 'str', *, campaign_id: 'Optional[str]' = None, allow_duplicates: 'Optional[bool]' = None, move_duplicates: 'Optional[bool]' = None, integration_name: 'Optional[str]' = None) -> 'Dict[str, Any]'",
    'build_move_body': "(from_prospect_list_id: 'str', to_prospect_list_id: 'str', prospect_ids: 'List[str]') -> 'Dict[str, Any]'",
    'build_working_settings_body': "(timezone: 'str', days: 'List[Dict[str, str]]') -> 'Dict[str, Any]'",
    'cancel_import': "(self, import_id: 'str') -> 'Any'",
    'create_campaign': "(self, name: 'str', sequence_template_id: 'str', steps: 'List[Dict[str, Any]]', *, prospect_list_id: 'Optional[str]' = None, prospect_ids: 'Optional[List[str]]' = None, color: 'Optional[str]' = None) -> 'Any'",
    'create_custom_variable': "(self, label: 'str') -> 'Any'",
    'create_message_template': "(self, template: 'Dict[str, Any]') -> 'Any'",
    'create_prospect_list': "(self, name: 'str', *, icon_color: 'Optional[str]' = None) -> 'Any'",
    'delete_message_template': "(self, message_template_id: 'str') -> 'Any'",
    'delete_prospect_list': "(self, prospect_list_id: 'str') -> 'Any'",
    'delete_prospects': "(self, prospect_list_id: 'str', prospect_ids: 'List[str]', prospects_in_campaign: 'str') -> 'Any'",
    'find_prospect_email': "(self, prospect_id: 'str') -> 'Any'",
    'get_campaign': "(self, campaign_id: 'str') -> 'Any'",
    'get_connection': "(self) -> 'Any'",
    'get_credits': "(self) -> 'Any'",
    'get_current_import': "(self) -> 'Any'",
    'get_daily_action_stats': "(self, action_type: 'str', date_from: 'str', *, date_to: 'Optional[str]' = None, campaign_ids: 'Optional[List[str]]' = None) -> 'Any'",
    'get_message_template': "(self, message_template_id: 'str') -> 'Any'",
    'get_next_invoice': "(self) -> 'Any'",
    'get_prospect': "(self, prospect_id: 'str') -> 'Any'",
    'get_prospect_email_search': "(self, prospect_id: 'str') -> 'Any'",
    'get_prospect_list': "(self, prospect_list_id: 'str') -> 'Any'",
    'get_stats': "(self, date_from: 'str', *, date_to: 'Optional[str]' = None, campaign_ids: 'Optional[List[str]]' = None, timezone: 'Optional[str]' = None) -> 'Any'",
    'get_working_settings': "(self) -> 'Any'",
    'import_prospects_by_url': "(self, prospects: 'List[Dict[str, Any]]', prospect_list_id: 'str', *, campaign_id: 'Optional[str]' = None, allow_duplicates: 'Optional[bool]' = None, move_duplicates: 'Optional[bool]' = None, integration_name: 'Optional[str]' = None) -> 'Any'",
    'iter_pages': "(fetch: 'Callable[..., Any]', *, page_size: 'int' = 100, max_items: 'Optional[int]' = None, **kwargs: 'Any') -> 'Iterator[Dict[str, Any]]'",
    'list_campaign_prospects': "(self, campaign_id: 'str', *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None, step_id: 'Optional[str]' = None, status: 'Optional[str]' = None) -> 'Any'",
    'list_campaigns': "(self) -> 'Dict[str, Any]'",
    'list_campaigns_page': "(self, *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None, state: 'Union[None, str, List[str]]' = None, search: 'Optional[str]' = None) -> 'Any'",
    'list_custom_variables': "(self) -> 'Any'",
    'list_email_accounts': "(self, *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None) -> 'Any'",
    'list_email_signatures': "(self, *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None) -> 'Any'",
    'list_imports': "(self, *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None) -> 'Any'",
    'list_message_templates': "(self, type: 'str', *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None, search: 'Optional[str]' = None) -> 'Any'",
    'list_prospect_filter_options': "(self, filter: 'str', *, prospect_list_id: 'Optional[str]' = None, search: 'Optional[str]' = None, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None) -> 'Any'",
    'list_prospect_lists': "(self) -> 'List[Dict[str, Any]]'",
    'list_prospect_lists_page': "(self, *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None, search: 'Optional[str]' = None, sort: 'Optional[str]' = None) -> 'Any'",
    'list_sequence_templates': "(self, *, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None, search: 'Optional[str]' = None) -> 'Any'",
    'mark_prospects_do_not_contact': "(self, prospect_list_id: 'str', prospect_ids: 'List[str]', prospects_in_campaign: 'str') -> 'Any'",
    'move_prospects': "(self, from_prospect_list_id: 'str', to_prospect_list_id: 'str', prospect_ids: 'List[str]') -> 'Any'",
    'pause_campaign': "(self, campaign_id: 'str') -> 'Any'",
    'rename_campaign': "(self, campaign_id: 'str', name: 'str') -> 'Any'",
    'resume_campaign': "(self, campaign_id: 'str') -> 'Any'",
    'search_prospects': "(self, *, prospect_list_id: 'Optional[str]' = None, search: 'Optional[str]' = None, filters: 'Optional[Dict[str, Any]]' = None, sort: 'Optional[Dict[str, str]]' = None, offset: 'Optional[int]' = None, limit: 'Optional[int]' = None) -> 'Any'",
    'set_prospect_custom_variable': "(self, prospect_id: 'str', key: 'str', value: 'str') -> 'Any'",
    'set_prospect_state': "(self, prospect_id: 'str', state: 'str') -> 'Any'",
    'start_prospect_import': "(self, kind: 'str', url: 'str', prospect_list_id: 'str', *, quantity: 'Optional[int]' = None, campaign_id: 'Optional[str]' = None, can_create_duplicates: 'Optional[bool]' = None, move_duplicates_to_other_list: 'Optional[bool]' = None) -> 'Any'",
    'test_connection': "(self) -> 'Any'",
    'update_campaign_step': "(self, campaign_id: 'str', step_id: 'str', *, message_template_id: 'Optional[str]' = None, email_account_id: 'Optional[str]' = None, delay: 'Optional[int]' = None) -> 'Any'",
    'update_message_template': "(self, message_template_id: 'str', changes: 'Dict[str, Any]') -> 'Any'",
    'update_prospect': "(self, prospect_id: 'str', fields: 'Dict[str, Any]') -> 'Any'",
    'update_prospect_list': "(self, prospect_list_id: 'str', *, name: 'Optional[str]' = None, icon_color: 'Optional[str]' = None) -> 'Any'",
    'update_working_settings': "(self, timezone: 'str', days: 'List[Dict[str, str]]') -> 'Any'",
}


def _members():
    return {n: str(inspect.signature(getattr(mod.WaalaxyClient, n)))
            for n in dir(mod.WaalaxyClient)
            if not n.startswith("__") and n != "_sleep" and callable(getattr(mod.WaalaxyClient, n))}


def test_membres_et_signatures_figes():
    assert _members() == EXPECTED_MEMBERS


def test_constructeur_fige():
    assert str(inspect.signature(mod.WaalaxyClient.__init__)) == "(self, api_key: 'Optional[str]' = None)"


def test_noms_importables():
    assert pkg.__all__ == ["WaalaxyClient", "WaalaxyPlanUpgradeRequired", "problem_code"]
    assert pkg.WaalaxyClient is mod.WaalaxyClient
    assert mod.BASE_URL == "https://developers.waalaxy.com"


def test_modules_sous_500_lignes():
    for path in (ROOT / "oto" / "tools" / "waalaxy").rglob("*.py"):
        assert len(path.read_text(encoding="utf-8").splitlines()) < 500, path.name
