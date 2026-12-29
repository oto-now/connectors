/// <reference types="vite/client" />
// Une valeur placée dans un chemin (`src/path-segment.ts`) : les cas communs de `connectors/_cases/path_segment.yaml`, joués
// aussi par `tests/test_path_segment.py`, et l'adresse que `fetch` envoie.
import { describe, expect, it } from "vitest"
import { PathSegmentRefused, pathSegment, type PathSlashes } from "../src/path-segment"
import { read } from "./schema-compiler"

type Case = { name: string; value: unknown; slashes?: PathSlashes; pattern?: string; written?: string; refused?: string }
const text = import.meta.glob("../../connectors/_cases/path_segment.yaml", { query: "?raw", import: "default", eager: true })
const { cases } = read(Object.values(text)[0] as string) as { cases: Case[] }
const play = (c: Case) => pathSegment(c.value, "item", { slashes: c.slashes, pattern: c.pattern })
const refusal = (run: () => unknown) => {
  try {
    run()
  } catch (error) {
    if (error instanceof PathSegmentRefused) return error.message
    throw error
  }
  return null
}

describe("path segment cases", () => {
  it.each(cases.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    if (c.written !== undefined) expect(play(c)).toBe(c.written)
    else expect(refusal(() => play(c))).toBe(`item ${c.refused}`)
  })

  it.each(cases.filter((c) => c.written !== undefined).map((c) => [c.name, c] as const))("%s reaches the vendor unchanged", (_name, c) => {
    const path = `/lists/l1/items/${play(c)}/end`
    expect(new URL(`https://api.example.test${path}`).pathname).toBe(path)
  })

  it("half a surrogate pair is refused", () => {
    expect(refusal(() => pathSegment("a\ud800", "item"))).toContain("control character")
  })
})
