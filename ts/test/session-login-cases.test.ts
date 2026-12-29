// Les cas communs de la connexion par session (`src/session-login-cases.ts`, sortis par la fabrique de
// `connectors/_cases/session_login.json`) : des données que le paquet de l'hôte joue contre son moteur. Ici, une référence qui
// les rejoue en JavaScript : sans elle, un motif lu autrement qu'en Python passerait. Aussi, ce que le profil Custom API refuse.
import { describe, expect, it } from "vitest"
import { authHeader } from "../src/custom-api/rules"
import { AUTH_KINDS } from "../src/custom-api/profile"
import { sessionLoginCases as cases } from "../src/session-login-cases"

const PATTERN = /^\^[A-Za-z0-9_-]{1,64}=\[[A-Za-z0-9,._~%+/=-]+\](?:\+|\{[0-9]{1,4}(?:,[0-9]{1,4})?\})\$$/
const SAFE = /^[!#$%&'*+.^_`|~0-9A-Za-z-]+=[!#-:<-[\]-~]+$/

function matcher(pattern: string): RegExp | null {
  if (!PATTERN.test(pattern)) return null
  try {
    return new RegExp(pattern)
  } catch {
    return null
  }
}

function life(given: unknown, fallback: number): number {
  const read = typeof given === "string" && /^[0-9]{1,9}s?$/.test(given) ? Number.parseInt(given, 10) : given
  const seconds = typeof read === "number" && Number.isInteger(read) && read > 0 ? read : fallback
  return Math.min(Math.max(seconds, cases.lifeMin), cases.lifeMax)
}

describe("session login cases", () => {
  it.each(cases.patterns.map((c) => [c.name, c] as const))("pattern, %s", (_name, c) => {
    expect(matcher(c.pattern) !== null).toBe(c.admitted)
  })

  it.each(cases.cookies.map((c) => [c.name, c] as const))("cookie, %s", (_name, c) => {
    const value = c.repeat ? c.repeat.prefix + c.repeat.char.repeat(c.repeat.times) : (c.value ?? "")
    expect(value.length <= cases.cookieMax && SAFE.test(value) && matcher(cases.pattern)?.test(value) === true).toBe(c.accepted)
  })

  it.each(cases.lives.map((c) => [c.name, c] as const))("life, %s", (_name, c) => {
    expect(life(c.given, c.default)).toBe(c.kept)
  })

  const bytes = (text: string) => new TextEncoder().encode(text)
  const latin = (body: Uint8Array) => Array.from(body, (byte) => String.fromCharCode(byte)).join("")

  it.each(cases.closedPages.map((c) => [c.name, c] as const))("text of a closed page, %s", (_name, c) => {
    expect(/^[!-~]{3,80}$/.test(c.text)).toBe(c.admitted)
  })

  it.each(cases.pages.map((c) => [c.name, c] as const))("page, %s", (_name, c) => {
    expect(latin(bytes("x".repeat(c.pad) + c.body).slice(0, cases.pageHead)).includes(c.text)).toBe(c.closed)
  })

  it.each(cases.wholeTexts.map((c) => [c.name, c] as const))("text of a whole body, %s", (_name, c) => {
    expect(/^[!-~](?:[ -~]{0,62}[!-~])?$/.test(c.text)).toBe(c.admitted)
  })

  it.each(cases.bodies.map((c) => [c.name, c] as const))("whole body, %s", (_name, c) => {
    expect(latin(bytes(c.body)).replace(/^[\t-\r ]+|[\t-\r ]+$/g, "") === c.text).toBe(c.refused)
  })

  it("should stay out of a Custom API, and take the Cookie header", () => {
    expect(AUTH_KINDS).not.toContain("session_login")
    expect(authHeader({ kind: "session_login" })).toBe("Cookie")
  })
})
