// Les cas communs du fichier dans un corps JSON (`src/inline-file-cases.ts`, sortis par la fabrique de
// `connectors/_cases/inline_file.yaml`) : des données que le paquet de l'hôte joue contre son moteur, avec un faux magasin
// de fichiers. Ici, leur forme : chaque fonction des cas encode un fichier dans son corps, `maxBytes` toujours dit ;
// chaque cas valide l'entrée et attend une requête ou l'un des trois refus d'un appel ; chaque objet envoyé porte les
// octets du fichier en base64 standard ; chaque fonction refusée nomme l'un des huit refus de la règle 29.
import { Ajv2020 } from "ajv/dist/2020.js"
import { describe, expect, it } from "vitest"
import { connectors } from "../src"
import {
  connector,
  inlineFileCallRefusals,
  inlineFileCases,
  inlineFileRefusals,
  inlineFileRefusedFunctions,
  inlineFileRejectedInputs,
  inlineFileStore,
} from "../src/inline-file-cases"
import type { ConnectorFunction } from "../src/types"

/** Les fonctions du connecteur des cas, sous le type du contrat (leurs clés facultatives lisibles). */
const caseFunctions: readonly ConnectorFunction[] = connector.functions

const ajv = new Ajv2020({ strictTypes: false, strictTuples: false, validateFormats: false })

/** Les octets d'un fichier du magasin en base64 standard, avec remplissage, sans saut de ligne. */
function base64Of(text: string): string {
  return btoa(String.fromCharCode(...new TextEncoder().encode(text)))
}

describe("inline file cases", () => {
  it("should stay out of the index: test data, not a connector a host declares", () => {
    expect(connectors.map((c) => c.name)).not.toContain(connector.name)
  })

  it("should name the eight refusals of rule 29 in order, each with a refused function", () => {
    expect([...inlineFileRefusals]).toEqual([
      "inline_file_not_placed", "inline_file_multipart", "inline_file_method", "inline_file_paginated",
      "inline_file_argument_type", "inline_file_template", "inline_file_first", "inline_file_max_bytes",
    ])
    expect(inlineFileRefusedFunctions.map((r) => r.refusal)).toEqual([...inlineFileRefusals])
  })

  it("should name the three refusals of a call, each with a case", () => {
    expect([...inlineFileCallRefusals]).toEqual(["file_too_large", "file_type_refused", "not_found"])
    expect(new Set(inlineFileCases.flatMap((c) => (c.refusal === undefined ? [] : [c.refusal])))).toEqual(
      new Set(inlineFileCallRefusals),
    )
  })

  it.each(caseFunctions.map((fn) => [fn.name, fn] as const))("%s: files encoded in the body, maxBytes said", (_name, fn) => {
    const validate = ajv.compile(fn.schema)
    for (const example of fn.examples) expect(validate(example.input), example.title).toBe(true)
    const inline = fn.request.inlineFiles ?? {}
    expect(Object.keys(inline).length).toBeGreaterThan(0)
    for (const spec of Object.values(inline)) {
      expect(spec.maxBytes).toBeGreaterThan(0)
      expect(Object.values(spec.item).filter((value) => value === "{base64}")).toHaveLength(1)
    }
  })

  it.each(inlineFileCases.map((c) => [c.name, c] as const))("%s: a valid input, one outcome", (_name, c) => {
    expect(connector.functions).toContain(c.function)
    expect(ajv.compile(c.function.schema)(c.input)).toBe(true)
    expect((c.request === undefined) !== (c.refusal === undefined)).toBe(true)
    expect(c.request === undefined).toBe(c.consumed === undefined)
    for (const id of c.consumed ?? []) {
      expect(inlineFileStore[id]).toBeDefined()
      expect(inlineFileStore[id]?.page).toBeUndefined()
    }
  })

  it("should send each file of the store in standard base64", () => {
    const sent = JSON.stringify(inlineFileCases.map((c) => c.request?.body ?? null))
    const encoded = Object.values(inlineFileStore).map((stored) => base64Of(stored.text))
    expect(encoded.some((value) => value.endsWith("=="))).toBe(true)
    expect(encoded.some((value) => value.endsWith("=") && !value.endsWith("=="))).toBe(true)
    for (const value of encoded) expect(sent).toContain(JSON.stringify(value))
  })

  it.each(inlineFileRejectedInputs.map((r) => [r.name, r] as const))("%s: refused by the input schema", (_name, r) => {
    expect(connector.functions).toContain(r.function)
    expect(ajv.compile(r.function.schema)(r.input)).toBe(false)
  })

  it.each(inlineFileRefusedFunctions.map((r) => [r.name, r] as const))("%s: outside the connector, encoding a file", (_name, r) => {
    expect(connector.functions).not.toContain(r.function)
    expect(r.function.request.inlineFiles).toBeDefined()
    expect(inlineFileRefusals).toContain(r.refusal)
  })
})
