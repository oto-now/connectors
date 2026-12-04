// Les cas communs du corps multipart/related (`src/multipart-related-cases.ts`, sortis par la fabrique de
// `connectors/_cases/multipart_related.yaml`) : des données que le paquet de l'hôte joue contre son moteur, avec un faux
// magasin de fichiers et la frontière que chaque cas injecte. Ici, leur forme : chaque fonction des cas envoie un corps
// multipart/related, un seul fichier, d'un argument requis ; chaque cas valide l'entrée et attend une requête ou le refus
// d'un appel ; chaque corps attendu est, au caractère près, la partie JSON (écrite par `JSON.stringify`) puis le fichier
// à son type, lignes finies par CRLF ; chaque fonction refusée nomme l'un des trois refus de la règle 30.
import { Ajv2020 } from "ajv/dist/2020.js"
import { describe, expect, it } from "vitest"
import { connectors, googleDrive } from "../src"
import {
  connector,
  multipartRelatedCallRefusals,
  multipartRelatedCases,
  multipartRelatedRefusals,
  multipartRelatedRefusedFunctions,
  multipartRelatedRejectedInputs,
  multipartRelatedStore,
} from "../src/multipart-related-cases"
import type { ConnectorFunction } from "../src/types"

/** Les fonctions du connecteur des cas, sous le type du contrat (leurs clés facultatives lisibles). */
const caseFunctions: readonly ConnectorFunction[] = connector.functions

const ajv = new Ajv2020({ strictTypes: false, strictTuples: false, validateFormats: false })

/** Le corps qu'un hôte compose : les métadonnées en JSON, puis le fichier à son type, chaque ligne finie par CRLF. */
function relatedBody(boundary: string, metadata: unknown, type: string, text: string): string {
  const lines = [`--${boundary}`, "Content-Type: application/json; charset=UTF-8", "", JSON.stringify(metadata),
    `--${boundary}`, `Content-Type: ${type}`, "", text, `--${boundary}--`]
  return lines.map((line) => `${line}\r\n`).join("")
}

describe("multipart related cases", () => {
  it("should stay out of the index: test data, not a connector a host declares", () => {
    expect(connectors.map((c) => c.name)).not.toContain(connector.name)
  })

  it("should name the three refusals of rule 30 in order, each with a refused function", () => {
    expect([...multipartRelatedRefusals]).toEqual([
      "multipart_without_files", "multipart_related_file_count", "multipart_related_file_optional",
    ])
    expect(multipartRelatedRefusedFunctions.map((r) => r.refusal)).toEqual([...multipartRelatedRefusals])
  })

  it("should name the refusal of a call, with a case", () => {
    expect([...multipartRelatedCallRefusals]).toEqual(["not_found"])
    expect(multipartRelatedCases.some((c) => c.refusal === "not_found")).toBe(true)
  })

  it.each(caseFunctions.map((fn) => [fn.name, fn] as const))("%s: one required file, sent related", (_name, fn) => {
    const validate = ajv.compile(fn.schema)
    for (const example of fn.examples) expect(validate(example.input), example.title).toBe(true)
    expect(fn.request.multipart).toBe("related")
    const files = Object.values(fn.request.files ?? {})
    expect(files).toHaveLength(1)
    expect(fn.schema.required).toContain(files[0])
  })

  it.each(multipartRelatedCases.map((c) => [c.name, c] as const))("%s: a valid input, one outcome", (_name, c) => {
    expect(connector.functions).toContain(c.function)
    expect(ajv.compile(c.function.schema)(c.input)).toBe(true)
    expect((c.request === undefined) !== (c.refusal === undefined)).toBe(true)
    expect(c.request === undefined).toBe(c.consumed === undefined)
    expect(c.request === undefined).toBe(c.boundary === undefined)
    for (const id of c.consumed ?? []) {
      expect(multipartRelatedStore[id]).toBeDefined()
      expect(multipartRelatedStore[id]?.page).toBeUndefined()
    }
  })

  it.each(multipartRelatedCases.flatMap((c) => (c.request === undefined ? [] : [[c.name, c] as const])))(
    "%s: the exact body, the JSON metadata then the file",
    (_name, c) => {
      const boundary = c.boundary ?? ""
      const argument = Object.values(c.function.request.files ?? {})[0] ?? ""
      const stored = multipartRelatedStore[String(c.input[argument])]
      expect(stored).toBeDefined()
      expect(c.request?.contentType).toBe(`multipart/related; boundary=${boundary}; type="application/json"`)
      const json = (c.request?.body ?? "").split("\r\n")[3] ?? ""
      expect(c.request?.body).toBe(relatedBody(boundary, JSON.parse(json), stored?.type ?? "", stored?.text ?? ""))
    },
  )

  it.each(multipartRelatedRejectedInputs.map((r) => [r.name, r] as const))("%s: refused by the input schema", (_name, r) => {
    expect(connector.functions).toContain(r.function)
    expect(ajv.compile(r.function.schema)(r.input)).toBe(false)
  })

  it.each(multipartRelatedRefusedFunctions.map((r) => [r.name, r] as const))("%s: outside the connector, sent related", (_name, r) => {
    expect(connector.functions).not.toContain(r.function)
    expect(r.function.request.multipart).toBe("related")
    expect(multipartRelatedRefusals).toContain(r.refusal)
  })
})

const update: ConnectorFunction | undefined = googleDrive.connector.functions.find(
  (fn) => fn.name === "google_drive.update_file_content",
)

describe("google_drive.upload_file", () => {
  const upload: ConnectorFunction | undefined = googleDrive.connector.functions.find((fn) => fn.name === "google_drive.upload_file")

  it("should upload one required file related, at the upload address under the host alone", () => {
    expect(googleDrive.connector.baseUrl).toBe("https://www.googleapis.com")
    expect(upload?.request.path).toBe("/upload/drive/v3/files")
    expect(upload?.request.multipart).toBe("related")
    expect(upload?.request.files).toEqual({ media: "file" })
    expect(upload?.schema.required).toContain("file")
    expect(upload?.request.constants?.query).toMatchObject({ uploadType: "multipart", supportsAllDrives: true })
  })

  it("should keep every other function under /drive/v3", () => {
    for (const fn of googleDrive.connector.functions) {
      if (fn !== upload && fn !== update) expect(fn.request.path.startsWith("/drive/v3/"), fn.name).toBe(true)
    }
  })
})

describe("google_drive.update_file_content", () => {
  it("should send one required file related to the file's own upload address, a new revision kept", () => {
    expect(update?.request.method).toBe("PATCH")
    expect(update?.request.path).toBe("/upload/drive/v3/files/{file_id}")
    expect(update?.request.multipart).toBe("related")
    expect(update?.request.files).toEqual({ media: "file" })
    expect(update?.request.body).toEqual({})
    expect(update?.schema.required).toEqual(["file_id", "file"])
    expect(update?.request.constants?.query).toMatchObject({
      uploadType: "multipart",
      supportsAllDrives: true,
      keepRevisionForever: true,
    })
  })

  it("should be confirmed before it replaces anything", () => {
    expect(update?.class).toBe("sensitive")
    expect(update?.confirm?.summary).toContain("{file_id}")
  })
})
