/// <reference types="vite/client" />
// La marque des comptes jamais partagés (`accounts_never_shared`, règle 35) dans la projection d'une description.
import { expect, it } from "vitest"
import { toDefinition } from "../src/custom-api"
import { read } from "./schema-compiler"

const text = import.meta.glob("../../connectors/linkedin_unipile/connector.yaml", { query: "?raw", import: "default", eager: true })
const description = read(Object.values(text)[0] as string) as { connector: Record<string, unknown> }
const marked = { ...description, connector: { ...description.connector, accounts_never_shared: true } }

it("should carry the mark when the description has it, and nothing otherwise", () => {
  const plain = toDefinition(description)
  const functions = plain.functions.map((fn) => ({ ...fn, requires: ["accountsNeverShared"] }))
  expect(toDefinition(marked)).toStrictEqual({ ...plain, accountsNeverShared: true, functions })
  expect("accountsNeverShared" in toDefinition(description)).toBe(false)
})
