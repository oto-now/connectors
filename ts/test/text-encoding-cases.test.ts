// Les cas communs d'un texte à encodage de repli (`src/text-encoding-cases.ts`, sortis par la fabrique de
// `connectors/_cases/text_encoding.json`), rejoués sur le `TextDecoder` de la plateforme, qui suit la table WHATWG.
import { describe, expect, it } from "vitest"
import { textEncodingCases as cases } from "../src/text-encoding-cases"

const hex = (bytes: Uint8Array): string => [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("")
const unhex = (text: string): Uint8Array => Uint8Array.from(text.match(/../g) ?? [], (pair) => Number.parseInt(pair, 16))

function kept(given: Uint8Array, maxBytes: number): Uint8Array | null {
  const mark = hex(given.subarray(0, 2))
  if (given.includes(0) || mark === "fffe" || mark === "feff") return given
  try {
    new TextDecoder("utf-8", { fatal: true }).decode(given)
    return given
  } catch {
    const text = new TextEncoder().encode(new TextDecoder(cases.encoding).decode(given))
    return text.byteLength > maxBytes ? null : text
  }
}

describe("text encoding cases", () => {
  it.each(cases.cases.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const text = kept(unhex(c.given), c.maxBytes)
    expect(text && hex(text)).toBe(c.kept)
  })
})
