"""Génère la sortie TypeScript, la sortie Python de données, les descriptions servies, la copie distribuée du schéma et la carte du parc, les écrit, ou vérifie que la sortie commitée est à jour."""
from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass

from . import (auth_cases, background_cases, body_cases, carte, cases, confirm_reads_cases, consent_cases, error_cases, file_cases,
               forward_cases, inline_file_cases, jwt_bearer_cases, keep_cases, list_body_cases, message_cases, multipart_related_cases,
               nested_body_cases, python, query_settings_cases, refresh_token_cases, same_id_cases, sends_cases, served,
               session_login_cases, setting_host_cases, setting_read_cases, strip_cases, terms_cases, text_encoding_cases)
from .descriptions import CONNECTORS, REPO, SCHEMA_PATH, load_all
from .typescript import GENERATED_MARK, SCHEMA_OUTPUT_NAME, Module, connector_module, index_source, schema_source

OUTPUT = REPO / "ts" / "src"
# Le schéma du format, tel que la lib le distribue : le profil Custom API (`oto.connectors.custom_api`) le lit à
# l'exécution, et les fichiers YAML ne partent pas dans la distribution. Une copie à l'octet près.
SCHEMA_OUTPUT = REPO / "oto" / "connectors" / "connector.schema.json"
SCHEMA_RELATIVE = "oto/connectors/connector.schema.json"


@dataclass
class Result:
    modules: list[Module]
    files: dict[str, str]
    python: str
    served: dict[str, str]
    carte: str
    schema: str


def generate(root: pathlib.Path = CONNECTORS) -> Result:
    """Toutes les descriptions et les cas communs (coût, fichier rendu, retrait de la sortie, clés gardées d'un objet
    embarqué, authentification, consentement, compte de service, jeton de rafraîchissement, connexion par session, texte à encodage de repli, conditions du service, table d'erreurs, corps entier, fonction longue, corps emboîté, corps
    en liste, fichier dans un corps JSON, corps multipart/related, message construit, transfert, lectures avant l'accord, ce
    qu'une fonction dit envoyer, même identifiant, hôte d'un réglage, réglage lu avec la clé), contrôlés d'abord : un seul fautif, et rien n'est
    généré."""
    descriptions = load_all(root)
    modules = [connector_module(description) for description in descriptions]
    files = {f"{m.connector}.ts": m.source for m in modules}
    files["index.ts"] = index_source(modules)
    files[cases.OUTPUT_NAME] = cases.typescript_source(cases.load(root / cases.CASES.relative_to(CONNECTORS)))
    files[file_cases.OUTPUT_NAME] = file_cases.typescript_source(
        file_cases.load(root / file_cases.CASES.relative_to(CONNECTORS)))
    files[strip_cases.OUTPUT_NAME] = strip_cases.typescript_source(
        strip_cases.load(root / strip_cases.CASES.relative_to(CONNECTORS)))
    files[keep_cases.OUTPUT_NAME] = keep_cases.typescript_source(
        keep_cases.load(root / keep_cases.CASES.relative_to(CONNECTORS)))
    files[auth_cases.OUTPUT_NAME] = auth_cases.typescript_source(auth_cases.load(root / auth_cases.CASES.relative_to(CONNECTORS)))
    files[consent_cases.OUTPUT_NAME] = consent_cases.typescript_source(
        consent_cases.load(root / consent_cases.CASES.relative_to(CONNECTORS)))
    files[jwt_bearer_cases.OUTPUT_NAME] = jwt_bearer_cases.typescript_source(
        jwt_bearer_cases.load(root / jwt_bearer_cases.CASES.relative_to(CONNECTORS)))
    files[refresh_token_cases.OUTPUT_NAME] = refresh_token_cases.typescript_source(
        refresh_token_cases.load(root / refresh_token_cases.CASES.relative_to(CONNECTORS)))
    files[session_login_cases.OUTPUT_NAME] = session_login_cases.typescript_source(
        session_login_cases.load(root / session_login_cases.CASES.relative_to(CONNECTORS)))
    files[text_encoding_cases.OUTPUT_NAME] = text_encoding_cases.typescript_source(
        text_encoding_cases.load(root / text_encoding_cases.CASES.relative_to(CONNECTORS)))
    files[terms_cases.OUTPUT_NAME] = terms_cases.typescript_source(
        terms_cases.load(root / terms_cases.CASES.relative_to(CONNECTORS)))
    files[error_cases.OUTPUT_NAME] = error_cases.typescript_source(
        error_cases.load(root / error_cases.CASES.relative_to(CONNECTORS)))
    files[body_cases.OUTPUT_NAME] = body_cases.typescript_source(
        body_cases.load(root / body_cases.CASES.relative_to(CONNECTORS)))
    files[background_cases.OUTPUT_NAME] = background_cases.typescript_source(
        background_cases.load(root / background_cases.CASES.relative_to(CONNECTORS)))
    files[nested_body_cases.OUTPUT_NAME] = nested_body_cases.typescript_source(
        nested_body_cases.load(root / nested_body_cases.CASES.relative_to(CONNECTORS)))
    files[list_body_cases.OUTPUT_NAME] = list_body_cases.typescript_source(
        list_body_cases.load(root / list_body_cases.CASES.relative_to(CONNECTORS)))
    files[inline_file_cases.OUTPUT_NAME] = inline_file_cases.typescript_source(
        inline_file_cases.load(root / inline_file_cases.CASES.relative_to(CONNECTORS)))
    files[multipart_related_cases.OUTPUT_NAME] = multipart_related_cases.typescript_source(
        multipart_related_cases.load(root / multipart_related_cases.CASES.relative_to(CONNECTORS)))
    files[message_cases.OUTPUT_NAME] = message_cases.typescript_source(
        message_cases.load(root / message_cases.CASES.relative_to(CONNECTORS)))
    files[forward_cases.OUTPUT_NAME] = forward_cases.typescript_source(
        forward_cases.load(root / forward_cases.CASES.relative_to(CONNECTORS)))
    files[confirm_reads_cases.OUTPUT_NAME] = confirm_reads_cases.typescript_source(
        confirm_reads_cases.load(root / confirm_reads_cases.CASES.relative_to(CONNECTORS)))
    files[sends_cases.OUTPUT_NAME] = sends_cases.typescript_source(
        sends_cases.load(root / sends_cases.CASES.relative_to(CONNECTORS)))
    files[query_settings_cases.OUTPUT_NAME] = query_settings_cases.typescript_source(
        query_settings_cases.load(root / query_settings_cases.CASES.relative_to(CONNECTORS)))
    files[same_id_cases.OUTPUT_NAME] = same_id_cases.typescript_source(
        same_id_cases.load(root / same_id_cases.CASES.relative_to(CONNECTORS)))
    files[setting_host_cases.OUTPUT_NAME] = setting_host_cases.typescript_source(
        setting_host_cases.load(root / setting_host_cases.CASES.relative_to(CONNECTORS)))
    files[setting_read_cases.OUTPUT_NAME] = setting_read_cases.typescript_source(
        setting_read_cases.load(root / setting_read_cases.CASES.relative_to(CONNECTORS)))
    schema_text = SCHEMA_PATH.read_text(encoding="utf-8")
    files[SCHEMA_OUTPUT_NAME] = schema_source(json.loads(schema_text))
    return Result(modules=modules, files=files, python=python.python_source(descriptions),
                  served=served.files(descriptions), carte=carte.markdown_source(descriptions, modules),
                  schema=schema_text)


def _generated_on_disk(output: pathlib.Path, pattern: str = "*.ts", mark: str = GENERATED_MARK) -> set[str]:
    if not output.is_dir():
        return set()
    return {
        path.name for path in output.glob(pattern)
        if path.read_text(encoding="utf-8").startswith(mark)
    }


def _write_dir(files: dict[str, str], output: pathlib.Path, pattern: str, mark: str) -> None:
    """Les fichiers générés d'un dossier, écrits ; ceux qui n'ont plus de source, retirés."""
    output.mkdir(parents=True, exist_ok=True)
    for gone in _generated_on_disk(output, pattern, mark) - set(files):
        (output / gone).unlink()
    for name, source in files.items():
        (output / name).write_text(source, encoding="utf-8")


def _stale_dir(files: dict[str, str], output: pathlib.Path, pattern: str, mark: str) -> list[str]:
    """Les fichiers générés d'un dossier qui diffèrent de leur source, ou qui n'en ont plus, par leur nom."""
    differ = [name for name, source in sorted(files.items())
              if not (output / name).exists() or (output / name).read_text(encoding="utf-8") != source]
    return differ + sorted(_generated_on_disk(output, pattern, mark) - set(files))


def write(result: Result, output: pathlib.Path = OUTPUT, python_output: pathlib.Path = python.OUTPUT,
          carte_output: pathlib.Path = carte.OUTPUT, served_output: pathlib.Path = served.OUTPUT,
          schema_output: pathlib.Path = SCHEMA_OUTPUT) -> None:
    _write_dir(result.files, output, "*.ts", GENERATED_MARK)
    python_output.parent.mkdir(parents=True, exist_ok=True)
    python_output.write_text(result.python, encoding="utf-8")
    _write_dir(result.served, served_output, "*.py", served.GENERATED_MARK)
    carte_output.write_text(result.carte, encoding="utf-8")
    schema_output.write_text(result.schema, encoding="utf-8")


def stale(result: Result, output: pathlib.Path = OUTPUT, python_output: pathlib.Path = python.OUTPUT,
          carte_output: pathlib.Path = carte.OUTPUT, served_output: pathlib.Path = served.OUTPUT,
          schema_output: pathlib.Path = SCHEMA_OUTPUT) -> list[str]:
    """Les fichiers dont la version commitée n'est pas celle que la fabrique produit : ceux de `ts/src/` par leur nom,
    le module Python de données, les descriptions servies et la carte du parc par leur chemin dans le dépôt."""
    differ = _stale_dir(result.files, output, "*.ts", GENERATED_MARK)
    if not python_output.exists() or python_output.read_text(encoding="utf-8") != result.python:
        differ.append(python.RELATIVE)
    differ += [f"{served.RELATIVE}/{name}" for name in _stale_dir(result.served, served_output, "*.py",
                                                                  served.GENERATED_MARK)]
    if not carte_output.exists() or carte_output.read_text(encoding="utf-8") != result.carte:
        differ.append(carte.RELATIVE)
    if not schema_output.exists() or schema_output.read_text(encoding="utf-8") != result.schema:
        differ.append(SCHEMA_RELATIVE)
    return differ
