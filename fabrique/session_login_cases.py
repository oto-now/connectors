"""Les cas communs de la connexion par session : `connectors/_cases/session_login.json`, joués par chaque moteur.

`auth.kind: session_login` (`docs/conception/compte.md`, « La connexion par session ») : quels motifs de cookie sont admis,
quels cookies un motif accepte, la durée gardée d'une session, quelle page HTML dit la session fermée (`closed_page`), et quel
corps est, entier, le texte d'un refus (`body: { text }`, `docs/conception/signal-de-refus.md`). Le fichier est du JSON, à l'octet celui que joue
oto-core : deux moteurs qui liraient un motif différemment laisseraient passer un en-tête injecté d'un seul côté.

La fabrique rejoue chaque cas sur la lecture de la lib (`oto.connectors.rules.session_login`), puis écrit
`ts/src/session-login-cases.ts`. `python -m fabrique --check` échoue quand ce module ne suit plus le fichier.
"""
from __future__ import annotations

import json
import pathlib

from oto.connectors.rules.checks import is_whole_text, whole_text_admitted
from oto.connectors.rules.session_login import (COOKIE_MAX, LIFE_MAX_S, LIFE_MIN_S, PAGE_HEAD, closed_page_admitted,
                                                  cookie_matcher, says_closed_page, session_life)

from .descriptions import CONNECTORS, REPO, DescriptionError
from .typescript import HEADER, js_block

CASES = CONNECTORS / "_cases" / "session_login.json"
OUTPUT_NAME = "session-login-cases.ts"

TYPES = '''
/**
 * `patterns` : un motif déclaré, admis ou refusé. `cookies` : la valeur que rend le service, contre `pattern`, en
 * correspondance entière et de `cookieMax` caractères au plus ; `repeat` remplace `value` par `prefix` suivi de `times` fois
 * `char`. `lives` : la durée rendue (`given`, absente si la clé manque) et celle gardée, de `lifeMin` à `lifeMax` secondes.
 * `closedPages` : un texte de `closedPage`, admis ou refusé. `pages` : ce texte est, ou non, entier dans les `pageHead` premiers
 * octets de la page, `pad` fois « x » puis `body`. `wholeTexts` : un texte de `body: { text }`, admis ou refusé. `bodies` : ce
 * texte est, ou non, le corps entier, blancs ASCII de bord retirés. Les corps sont en UTF-8.
 */
export type SessionLoginCases = {
  readonly about: string
  readonly cookieMax: number
  readonly lifeMin: number
  readonly lifeMax: number
  readonly pageHead: number
  readonly pattern: string
  readonly patterns: readonly { readonly name: string; readonly pattern: string; readonly admitted: boolean }[]
  readonly cookies: readonly {
    readonly name: string
    readonly value?: string
    readonly repeat?: { readonly prefix: string; readonly char: string; readonly times: number }
    readonly accepted: boolean
  }[]
  readonly lives: readonly { readonly name: string; readonly given?: unknown; readonly default: number; readonly kept: number }[]
  readonly closedPages: readonly { readonly name: string; readonly text: string; readonly admitted: boolean }[]
  readonly pages: readonly {
    readonly name: string
    readonly text: string
    readonly pad: number
    readonly body: string
    readonly closed: boolean
  }[]
  readonly wholeTexts: readonly { readonly name: string; readonly text: string; readonly admitted: boolean }[]
  readonly bodies: readonly { readonly name: string; readonly text: string; readonly body: string; readonly refused: boolean }[]
}
'''


def cookie_value(case: dict) -> str:
    """Le cookie d'un cas, écrit ou composé."""
    if "value" in case:
        return case["value"]
    repeat = case["repeat"]
    return repeat["prefix"] + repeat["char"] * repeat["times"]


def page_bytes(case: dict) -> bytes:
    """La page d'un cas : `pad` fois « x », puis `body`, en UTF-8."""
    return ("x" * case["pad"] + case["body"]).encode("utf-8")


def load(path: pathlib.Path = CASES) -> dict:
    """Le fichier, chaque cas rejoué sur la lecture de la lib ; `DescriptionError` nommant le premier qui diffère."""
    data = json.loads(path.read_text(encoding="utf-8"))
    at = path.name
    if ((data["cookieMax"], data["lifeMin"], data["lifeMax"], data["pageHead"])
            != (COOKIE_MAX, LIFE_MIN_S, LIFE_MAX_S, PAGE_HEAD)):
        raise DescriptionError(f"{at}: cookieMax, lifeMin, lifeMax and pageHead are not those of the library")
    matches = cookie_matcher(data["pattern"])
    if matches is None:
        raise DescriptionError(f"{at}: pattern is not of the admitted form")
    checks = [("patterns", c["name"], (cookie_matcher(c["pattern"]) is not None) is c["admitted"]) for c in data["patterns"]]
    checks += [("cookies", c["name"], matches(cookie_value(c)) is c["accepted"]) for c in data["cookies"]]
    checks += [("lives", c["name"], session_life(c.get("given"), c["default"]) == c["kept"]) for c in data["lives"]]
    checks += [("closedPages", c["name"], closed_page_admitted(c["text"]) is c["admitted"]) for c in data["closedPages"]]
    checks += [("pages", c["name"], says_closed_page(c["text"], page_bytes(c)) is c["closed"]) for c in data["pages"]]
    checks += [("wholeTexts", c["name"], whole_text_admitted(c["text"]) is c["admitted"]) for c in data["wholeTexts"]]
    checks += [("bodies", c["name"], is_whole_text(c["text"], c["body"].encode("utf-8")) is c["refused"])
               for c in data["bodies"]]
    for group, name, same in checks:
        if not same:
            raise DescriptionError(f"{at}: {group}, {name!r}: the library reads it otherwise")
    return data


def typescript_source(data: dict) -> str:
    """`ts/src/session-login-cases.ts` : le type du fichier et ses cas."""
    return (HEADER.format(source=CASES.relative_to(REPO)) + "\n" + TYPES
            + "\n/** The common cases of a session opened with a login and a password, in the order of the file. */\n"
            + "export const sessionLoginCases: SessionLoginCases = " + js_block(data, 0) + "\n")
