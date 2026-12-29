"""Les cas communs d'un texte à encodage de repli : `connectors/_cases/text_encoding.json`, joués par chaque moteur.

`output.file.fallback_encoding` (`docs/conception/fichiers.md`) : les octets reçus, la borne, et les octets rangés. Le fichier
est du JSON, à l'octet celui que joue oto-core. La fabrique rejoue chaque cas sur la lecture de la lib
(`oto.connectors.rules.text_encoding`), puis écrit `ts/src/text-encoding-cases.ts`.
"""
from __future__ import annotations

import json
import pathlib

from oto.connectors.rules.text_encoding import FALLBACK_ENCODING, as_utf8

from .descriptions import CONNECTORS, REPO, DescriptionError
from .typescript import HEADER, js_block

CASES = CONNECTORS / "_cases" / "text_encoding.json"
OUTPUT_NAME = "text-encoding-cases.ts"

TYPES = '''
/**
 * `given` : les octets reçus, en hexadécimal, sous la borne `maxBytes`. `kept` : les octets rangés sous `fallbackEncoding`,
 * `null` quand le texte converti passe la borne (`file_too_large`).
 */
export type TextEncodingCases = {
  readonly about: string
  readonly encoding: "windows-1252"
  readonly cases: readonly { readonly name: string; readonly given: string; readonly maxBytes: number; readonly kept: string | null }[]
}
'''


def load(path: pathlib.Path = CASES) -> dict:
    """Le fichier, chaque cas rejoué sur la lecture de la lib ; `DescriptionError` nommant le premier qui diffère."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["encoding"] != FALLBACK_ENCODING:
        raise DescriptionError(f"{path.name}: encoding is not that of the library")
    for case in data["cases"]:
        kept = as_utf8(bytes.fromhex(case["given"]), case["maxBytes"])
        if (None if kept is None else kept.hex()) != case["kept"]:
            raise DescriptionError(f"{path.name}: {case['name']!r}: the library reads it otherwise")
    return data


def typescript_source(data: dict) -> str:
    """`ts/src/text-encoding-cases.ts` : le type du fichier et ses cas."""
    return (HEADER.format(source=CASES.relative_to(REPO)) + "\n" + TYPES
            + "\n/** The common cases of a text file with a fallback encoding, in the order of the file. */\n"
            + "export const textEncodingCases: TextEncodingCases = " + js_block(data, 0) + "\n")
