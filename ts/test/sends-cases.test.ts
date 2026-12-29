// Les cas communs de ce qu'une fonction dit envoyer (`src/sends-cases.ts`, sortis par la fabrique de
// `connectors/_cases/sends.yaml`) : des données que le paquet de l'hôte joue contre sa déclaration. Ici, leur forme, leur
// projection, et le refus de ces clés dans une définition Custom API.
/// <reference types="vite/client" />
import { describe, expect, it } from "vitest"
import { connectors } from "../src"
import { connectorSchema } from "../src/connector-schema"
import { toDefinition } from "../src/custom-api"
import { connector, sendsCases, sendsRefusals } from "../src/sends-cases"
import type { Connector } from "../src/types"
import { compile } from "./schema-compiler"

const accepted = sendsCases.filter((one) => one.refusal === undefined)
const refused = sendsCases.filter((one) => one.refusal !== undefined)
const named = (name: string) => sendsCases.find((one) => one.name === name)?.description

describe("sends cases", () => {
  it("should be projected by toDefinition as the fabrique generates them", () => {
    expect(toDefinition(named("hosted"))).toStrictEqual(connector)
  })

  it("should carry sends as written, and nothing when it is not", () => {
    const personal: Connector = toDefinition(named("personal"))
    expect(personal.functions.map((fn) => fn.sends)).toEqual([true, false, undefined, undefined])
    expect(personal.sendLimits).toBeUndefined()
    expect(toDefinition(named("shared")).functions.map((fn) => "sends" in fn || "send" in fn)).toEqual([true, false, false])
  })

  it("should stay out of the index: test data, not connectors a host declares", () => {
    const names = connectors.map((one) => one.name)
    for (const one of accepted) expect(names).not.toContain(toDefinition(one.description).name)
  })

  it("should give every refusal a case, and refuse the form by the schema alone", () => {
    expect(new Set(refused.map((one) => one.refusal))).toEqual(new Set(sendsRefusals))
    for (const one of sendsCases) expect(compile(connectorSchema)(one.description).length > 0, one.name).toBe(one.refusal === "form")
  })
})
