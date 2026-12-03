// Les cas communs du message construit (`src/message-cases.ts`, sortis par la fabrique de `connectors/_cases/message.yaml`) :
// des données que le paquet de l'hôte joue contre son moteur, avec un faux magasin de fichiers et ses frontières
// injectées. Ici, leur forme : chaque fonction des cas construit un message ; chaque cas valide l'entrée et attend un
// message et une requête, ou l'un des trois refus d'un appel ; le corps porte à `at` le message en base64url sans
// remplissage, chaque ligne finie par CRLF ; chaque pièce jointe y est en base64 ; chaque fonction refusée nomme l'un
// des six refus de la règle 31.
import { Ajv2020 } from "ajv/dist/2020.js"
import { describe, expect, it } from "vitest"
import { connectors } from "../src"
import {
  connector,
  messageCallRefusals,
  messageCases,
  messageRefusals,
  messageRefusedFunctions,
  messageRejectedInputs,
  messageStore,
} from "../src/message-cases"
import type { ConnectorFunction } from "../src/types"

/** Les fonctions du connecteur des cas, sous le type du contrat (leurs clés facultatives lisibles). */
const caseFunctions: readonly ConnectorFunction[] = connector.functions

const ajv = new Ajv2020({ strictTypes: false, strictTuples: false, validateFormats: false })

const bytesOf = (text: string): Uint8Array => new TextEncoder().encode(text)
const base64Of = (bytes: Uint8Array): string => btoa(String.fromCharCode(...bytes))

/** Le message en base64url sans remplissage, chaque ligne finie par CRLF. */
function rawOf(lines: readonly string[]): string {
  return base64Of(bytesOf(lines.map((line) => `${line}\r\n`).join("")))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "")
}

function at(body: unknown, path: string): unknown {
  return path.split(".").reduce<unknown>((node, key) => (node as { [key: string]: unknown } | undefined)?.[key], body)
}

describe("message cases", () => {
  it("should stay out of the index: test data, not a connector a host declares", () => {
    expect(connectors.map((c) => c.name)).not.toContain(connector.name)
  })

  it("should name the six refusals of rule 31 in order, each with a refused function", () => {
    expect([...messageRefusals]).toEqual([
      "message_body_form", "message_place", "message_method", "message_paginated", "message_argument_type",
      "message_max_bytes",
    ])
    expect(messageRefusedFunctions.map((r) => r.refusal)).toEqual([...messageRefusals])
  })

  it("should name the three refusals of a call, each with a case", () => {
    expect([...messageCallRefusals]).toEqual(["message_header_control", "not_found", "file_too_large"])
    expect(new Set(messageCases.flatMap((c) => (c.refusal === undefined ? [] : [c.refusal])))).toEqual(
      new Set(messageCallRefusals),
    )
  })

  it.each(caseFunctions.map((fn) => [fn.name, fn] as const))("%s: a built message, maxBytes with attachments", (_name, fn) => {
    const validate = ajv.compile(fn.schema)
    for (const example of fn.examples) expect(validate(example.input), example.title).toBe(true)
    const message = fn.request.message
    expect(message).toBeDefined()
    expect(message?.maxBytes === undefined).toBe(message?.attachments === undefined)
  })

  it.each(messageCases.map((c) => [c.name, c] as const))("%s: a valid input, one outcome", (_name, c) => {
    expect(connector.functions).toContain(c.function)
    expect(ajv.compile(c.function.schema)(c.input)).toBe(true)
    expect((c.request === undefined) !== (c.refusal === undefined)).toBe(true)
    expect(c.request === undefined).toBe(c.message === undefined)
    expect(c.request === undefined).toBe(c.consumed === undefined)
    for (const id of c.consumed ?? []) expect(messageStore[id]?.page).toBeUndefined()
  })

  it.each(messageCases.flatMap((c) => (c.message === undefined ? [] : [[c.name, c] as const])))(
    "%s: the body holds the message in base64url at its place",
    (_name, c) => {
      const spec = (c.function as ConnectorFunction).request.message
      expect(at(c.request?.body, spec?.at ?? "")).toBe(rawOf(c.message ?? []))
      for (const line of c.message ?? []) expect(line).not.toMatch(/[\r\n]/)
      expect(c.message?.at(-1)).not.toBe("")
      for (const boundary of c.boundaries ?? []) {
        expect(c.message).toContain(`--${boundary}`)
        expect(c.message).toContain(`--${boundary}--`)
      }
    },
  )

  it("should attach each file of the store in base64, in lines of 76 characters at most", () => {
    const lines = messageCases.flatMap((c) => c.message ?? [])
    for (const line of lines) expect(line.length).toBeLessThanOrEqual(998)
    const attached = messageCases.flatMap((c) => (c.message === undefined ? [] : ((c.input.attachments as string[]) ?? [])))
    for (const id of attached) {
      const stored = messageStore[id]
      expect(stored).toBeDefined()
      expect(lines).toContain(base64Of(bytesOf(stored?.text ?? "")))
    }
  })

  it.each(messageRejectedInputs.map((r) => [r.name, r] as const))("%s: refused by the input schema", (_name, r) => {
    expect(connector.functions).toContain(r.function)
    expect(ajv.compile(r.function.schema)(r.input)).toBe(false)
  })

  it.each(messageRefusedFunctions.map((r) => [r.name, r] as const))("%s: outside the connector, building a message", (_name, r) => {
    expect(connector.functions).not.toContain(r.function)
    expect(r.function.request.message).toBeDefined()
    expect(messageRefusals).toContain(r.refusal)
  })
})
