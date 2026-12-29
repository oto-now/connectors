/// <reference types="vite/client" />
// Les conditions du service (`terms`, règle 38) dans la projection d'une description, et leurs cas communs
// (`src/terms-cases.ts`, sortis par la fabrique de `connectors/_cases/terms.yaml`).
import { expect, it } from "vitest"
import { toDefinition } from "../src/custom-api"
import { termsCases } from "../src/terms-cases"
import { read } from "./schema-compiler"

const text = import.meta.glob("../../connectors/sellsy/connector.yaml", { query: "?raw", import: "default", eager: true })
const { connector, ...rest } = read(Object.values(text)[0] as string) as { connector: Record<string, unknown> }
const { terms: _, ...without } = connector

it("should carry the terms in the keys of the output, and nothing without them", () => {
  const page = { url: "https://www.example.com/terms", checked_on: "2026-12-29" }
  const projected = (terms: unknown) => toDefinition({ ...rest, connector: { ...without, terms } })
  expect(projected(page)).toMatchObject({ terms: { url: page.url, checkedOn: page.checked_on } })
  expect(projected({ none: "open_data" })).toMatchObject({ terms: { none: "open_data" } })
  expect("terms" in toDefinition({ ...rest, connector: without })).toBe(false)
})

it("should accept what the host reads as a page or as none", () => {
  for (const { name, terms } of termsCases.accepted) {
    expect(terms.none === undefined ? new URL(terms.url).protocol : "https:", name).toBe("https:")
  }
  expect(new Set(termsCases.refused.map((c) => c.name)).size).toBe(termsCases.refused.length)
})
