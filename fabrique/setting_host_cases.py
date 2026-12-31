"""Les cas communs de l'hôte d'un réglage `url` : `connectors/_cases/setting_host.yaml` (règle 41).

Une adresse admise ou refusée par le motif `host`, et une adresse rendue avec un jeton, comparée à celle de l'application. La
fabrique les rejoue sur la règle de la lib (`oto/connectors/rules/setting_host.py`), puis écrit `ts/src/setting-host-cases.ts`.
"""
from __future__ import annotations

import pathlib

import yaml

from oto.connectors.rules.setting_host import same_host, setting_host_problem

from .descriptions import CONNECTORS, REPO, DescriptionError
from .typescript import HEADER, js_block

CASES = CONNECTORS / "_cases" / "setting_host.yaml"
OUTPUT_NAME = "setting-host-cases.ts"


def load(path: pathlib.Path = CASES) -> dict:
    """Le fichier, chaque cas rejoué ; `DescriptionError` nommant le premier qui diffère."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for kind, admitted in (("accepted", True), ("refused", False)):
        for case in data[kind]:
            problem = setting_host_problem(data["host"], case["value"])
            if (problem is None) is not admitted:
                raise DescriptionError(f"{path.name}: {case['name']!r}: expected {kind}, got {problem or 'accepted'}")
    for case in data["same_host"]:
        if same_host(case["login"], case["given"]) is not case["same"]:
            raise DescriptionError(f"{path.name}: {case['name']!r}: expected same: {case['same']}")
    return data


def typescript_source(data: dict) -> str:
    """`ts/src/setting-host-cases.ts` : le motif, les adresses admises, les refusées et les comparaisons."""
    return (HEADER.format(source=CASES.relative_to(REPO)) + "\n"
            + "/** The common cases of `host` on a url setting: values a host accepts or refuses, and the address a token response gives, compared. */\n"
            + "export type SettingHostCases = {\n"
            + "  readonly host: string\n"
            + "  readonly accepted: readonly { readonly name: string; readonly value: string }[]\n"
            + "  readonly refused: readonly { readonly name: string; readonly value: string }[]\n"
            + "  readonly sameHost: readonly { readonly name: string; readonly login: string; readonly given: string | null; readonly same: boolean }[]\n"
            + "}\n\n"
            + "export const settingHostCases: SettingHostCases = "
            + js_block({"host": data["host"], "accepted": data["accepted"], "refused": data["refused"], "sameHost": data["same_host"]}, 0)
            + "\n")
