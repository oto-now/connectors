// Les cas communs des lectures faites avant l'accord (`src/confirm-reads-cases.ts`, sortis par la fabrique de
// `connectors/_cases/confirm_reads.yaml`) : des données que le paquet de l'hôte joue contre sa déclaration. Ici, leur forme.
/// <reference types="vite/client" />
import { describe, expect, it } from "vitest"
import { confirmReadsRefusals, confirmReadsRefused, connector } from "../src/confirm-reads-cases"
import { connectors } from "../src"
import { toDefinition } from "../src/custom-api"
import type { ConnectorFunction } from "../src/types"
import { read } from "./schema-compiler"

const text = import.meta.glob("../../connectors/_cases/confirm_reads.yaml", { query: "?raw", import: "default", eager: true })

const functions: readonly ConnectorFunction[] = connector.functions

describe("confirm reads cases", () => {
  it("should be projected by toDefinition as the fabrique generates them", () => {
    const { refused: _refused, ...description } = read(Object.values(text)[0] as string) as { refused: unknown }
    expect(toDefinition(description)).toStrictEqual(connector)
  })

  it("should stay out of the index: test data, not a connector a host declares", () => {
    expect(connectors.map((c) => c.name)).not.toContain(connector.name)
  })

  it("should give every refusal a case, on a function of the connector that reads", () => {
    expect(new Set(confirmReadsRefused.map((one) => one.refusal))).toEqual(new Set(confirmReadsRefusals))
    for (const one of confirmReadsRefused) expect(functions.find((fn) => fn.name === one.of)?.confirm?.reads, one.name).toBeDefined()
  })

  it("should name each read by a function of its connector, in the cases and in every generated connector", () => {
    for (const one of [connector, ...connectors]) {
      const names: readonly string[] = one.functions.map((fn) => fn.name)
      for (const fn of one.functions as readonly ConnectorFunction[]) for (const read of fn.confirm?.reads ?? []) expect(names).toContain(read.function)
    }
  })
})
