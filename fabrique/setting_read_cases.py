"""Les cas communs d'un réglage lu avec la clé : `connectors/_cases/setting_read.yaml` (règle 43).

La fabrique rejoue chaque réponse sur `setting_read.read_value`, puis écrit `ts/src/setting-read-cases.ts`, que le paquet de
l'hôte joue sur sa propre lecture. Le moteur Python n'a rien à jouer : il ne fait pas cette lecture.
"""
from __future__ import annotations

import pathlib

import yaml

from .descriptions import CONNECTORS, REPO, DescriptionError
from .setting_read import READ_REFUSALS, read_value
from .typescript import HEADER, js_block, setting_fields

CASES = CONNECTORS / "_cases" / "setting_read.yaml"
OUTPUT_NAME = "setting-read-cases.ts"


def load(path: pathlib.Path = CASES) -> dict:
    """Le fichier, chaque réponse rejouée ; `DescriptionError` nommant la première qui diffère."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for case in data["answers"]:
        expected = (case.get("value"), case.get("refusal"))
        got = read_value(data["setting"], case["status"], case["answer"])
        if got != expected or (expected[1] is not None and expected[1] not in READ_REFUSALS):
            raise DescriptionError(f"{path.name}: {case['name']!r}: expected {expected}, got {got}")
    return data


def typescript_source(data: dict) -> str:
    """`ts/src/setting-read-cases.ts` : le réglage, le compte, la requête attendue et le sort de chaque réponse."""
    return (HEADER.format(source=CASES.relative_to(REPO)) + '\nimport type { Setting } from "./types"\n\n'
            + "/** Why a read gave no value: the key refused, the service out of reach, an answer without an admitted value. */\n"
            + "export type SettingReadRefusal = " + " | ".join(f'"{code}"' for code in READ_REFUSALS) + "\n\n"
            + "/** The common cases of `readFrom`: the request sent with the key (auth `bearer` on `api_key`), and what each answer gives. */\n"
            + "export type SettingReadCases = {\n"
            + "  readonly setting: Setting\n"
            + "  readonly credential: { readonly [field: string]: string }\n"
            + "  readonly request: { readonly method: string; readonly url: string; readonly headers: { readonly [name: string]: string }; readonly body: unknown }\n"
            + "  readonly answers: readonly { readonly name: string; readonly status: number; readonly answer: unknown; readonly value?: string; readonly refusal?: SettingReadRefusal }[]\n"
            + "}\n\n"
            + "export const settingReadCases: SettingReadCases = "
            + js_block({**data, "setting": setting_fields(data["setting"])}, 0) + "\n")
