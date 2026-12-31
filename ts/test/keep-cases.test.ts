// Les cas communs de `output.keep` (`src/keep-cases.ts`, sortis par la fabrique de `connectors/_cases/keep.yaml`) : des
// données que le paquet de l'hôte joue contre son moteur. Ici, leur forme : chaque cas appelle une fonction du connecteur
// des cas qui garde des clés d'un objet embarqué, et attend la sortie taillée ou le refus de l'appel ; chaque sortie
// refusée nomme l'un des cinq refus de la règle 32.
import { Ajv2020 } from "ajv/dist/2020.js"
import { describe, expect, it } from "vitest"
import { connector, keepAnswerRefusals, keepCases, keepRefusals, keepRefusedOutputs } from "../src/keep-cases"
import { connectors } from "../src"
import { keepRefusal } from "../src/custom-api/rules"
import type { Output } from "../src/types"

const ajv = new Ajv2020({ strictTypes: false, strictTuples: false, validateFormats: false })

describe("keep cases", () => {
  it("should stay out of the index: test data, not a connector a host declares", () => {
    expect(connectors.map((c) => c.name)).not.toContain(connector.name)
  })

  it("should name the five refusals of rule 32 and the two refusals of an answer", () => {
    expect([...keepRefusals].sort()).toEqual(["keep_key_malformed", "keep_optional_unknown", "keep_optional_unprojected", "keep_path_malformed", "keep_path_overlaps"])
    expect([...keepAnswerRefusals]).toEqual(["keep_not_an_object", "keep_path_missing"])
  })

  it.each(connector.functions.map((fn) => [fn.name, fn] as const))("%s: schema compiles, holds its examples, keeps", (_name, fn) => {
    const validate = ajv.compile(fn.schema)
    for (const example of fn.examples) expect(validate(example.input), example.title).toBe(true)
    const output: Output | undefined = fn.output
    expect(Object.keys(output?.keep ?? {}).length).toBeGreaterThan(0)
  })

  it.each(keepCases.map((c) => [c.name, c] as const))("%s: a function of the case connector, a shaped output or a refusal", (_name, c) => {
    expect(connector.functions).toContain(c.function)
    expect("shaped" in c).not.toBe("refusal" in c)
    if ("refusal" in c) expect(keepAnswerRefusals).toContain(c.refusal)
    const output: Output | undefined = c.function.output
    if ("shaped" in c && output?.items !== undefined) expect(Array.isArray(c.shaped)).toBe(true)
  })

  it("should cover both outcomes", () => {
    expect(keepCases.some((c) => "shaped" in c)).toBe(true)
    expect(keepCases.some((c) => "refusal" in c)).toBe(true)
  })

  it("should carry paths and kept keys as declared", () => {
    const getCarePlan = connector.functions.find((fn) => fn.name === "keep_cases.get_care_plan")
    expect(getCarePlan?.output?.keep).toEqual({ "sessions.patient": ["id"] })
    const optional: Output | undefined = connector.functions.find((fn) => fn.name === "keep_cases.get_invoice_optional")?.output
    expect(optional?.keepOptional).toEqual(["patient"])
    // `output.sample` est une garde de la fabrique : jamais dans une définition générée.
    for (const fn of connector.functions) expect(Object.keys(fn.output ?? {})).not.toContain("sample")
  })

  it("should be judged by the TypeScript copy of rule 32 as by the fabrique", () => {
    for (const fn of connector.functions) {
      const output: Output | undefined = fn.output
      expect(keepRefusal(output?.keep ?? {}, output?.strip), fn.name).toBeNull()
    }
    const shared = keepRefusedOutputs.filter((r) => r.output.keepOptional === undefined)
    for (const r of shared) expect(keepRefusal(r.output.keep ?? {}, r.output.strip)?.slice(0, 2), r.name).toEqual([r.refusal, r.path])
  })

  it.each(keepRefusedOutputs.map((r) => [r.name, r] as const))("%s: one refusal, on a path it declares", (_name, r) => {
    expect(keepRefusals).toContain(r.refusal)
    expect([...Object.keys(r.output.keep ?? {}), ...(r.output.keepOptional ?? [])]).toContain(r.path)
  })
})
