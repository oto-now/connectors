// Les cas communs du transfert d'un message (`src/forward-cases.ts`, sortis par la fabrique de
// `connectors/_cases/forward.yaml`) : des données que le paquet de l'hôte joue contre son moteur. Ici, leur forme.
/// <reference types="vite/client" />
import { describe, expect, it } from "vitest"
import { connectors } from "../src"
import { toDefinition } from "../src/custom-api"
import { connector, forwardCallRefusals, forwardCases, forwardRefusals, forwardRefusedFunctions } from "../src/forward-cases"
import type { ConnectorFunction } from "../src/types"
import { read } from "./schema-compiler"

const text = import.meta.glob("../../connectors/_cases/forward.yaml", { query: "?raw", import: "default", eager: true })

describe("forward cases", () => {
  it("should be projected by toDefinition as the fabrique generates them", () => {
    const { cases: _cases, refused: _refused, ...description } = read(Object.values(text)[0] as string) as { cases: unknown; refused: unknown }
    expect(toDefinition(description)).toStrictEqual(connector)
  })

  it("should stay out of the index, and give every refusal a case", () => {
    expect(connectors.map((c) => c.name)).not.toContain(connector.name)
    expect(new Set(forwardRefusedFunctions.map((one) => one.refusal))).toEqual(new Set(forwardRefusals))
    expect(new Set(forwardCases.flatMap((one) => one.refusal ?? []))).toEqual(new Set(forwardCallRefusals))
  })

  it("should name the two reads by a function of its connector, in the cases and in every generated connector", () => {
    for (const one of [connector, ...connectors]) {
      const names: readonly string[] = one.functions.map((fn) => fn.name)
      for (const { request } of one.functions as readonly ConnectorFunction[]) {
        const forward = request.message?.forward
        if (forward) for (const { function: name } of [forward.message, forward.files]) expect(names).toContain(name)
      }
    }
  })
})
