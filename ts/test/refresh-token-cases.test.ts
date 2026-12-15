// Les cas communs du jeton de rafraîchissement (`src/refresh-token-cases.ts`, sortis par la fabrique de
// `connectors/_cases/refresh_token.yaml`) : des données que le paquet de l'hôte joue contre son moteur. Ici, leur forme,
// et une référence qui les rejoue : la requête de jeton, l'en-tête `Authorization` derrière `prefix`, l'en-tête du
// connecteur résolu sur les réglages du compte.
import { describe, expect, it } from "vitest"
import { refreshTokenCases, type RefreshTokenCase } from "../src/refresh-token-cases"

const REJECTED = ["invalid_grant", "invalid_client", "invalid_code"]

function field(c: RefreshTokenCase, name: string): string {
  const found = c.values[name]
  if (found === undefined) throw new Error(`no value for ${name}`)
  return found
}

/** La référence : l'adresse, l'en-tête Basic éventuel et le corps de la requête de jeton. */
function tokenRequest(c: RefreshTokenCase): { url: string; authorization?: string; body: string | Record<string, string> } {
  const auth = c.auth
  if (auth.kind !== "oauth2_refresh_token") throw new Error(`not a refresh token: ${auth.kind}`)
  const url = auth.tokenUrl ?? auth.tokenUrls.values[c.settingValues[auth.tokenUrls.setting] as string]
  if (url === undefined) throw new Error("no token address")
  const pairs: [string, string][] = [["grant_type", "refresh_token"], ["refresh_token", field(c, auth.refreshToken)]]
  const out: { url: string; authorization?: string } = { url }
  if (auth.clientAuth === "basic") out.authorization = `Basic ${btoa(`${field(c, auth.clientId)}:${field(c, auth.clientSecret)}`)}`
  else pairs.push(["client_id", field(c, auth.clientId)], ["client_secret", field(c, auth.clientSecret)])
  const body = auth.tokenRequest === "form" ? new URLSearchParams(pairs).toString() : Object.fromEntries(pairs)
  return { ...out, body }
}

/** La référence : ce que donne la réponse, les en-têtes de l'appel et l'échéance, ou le refus. */
function outcome(c: RefreshTokenCase): RefreshTokenCase["outcome"] {
  const { status, body } = c.tokenAnswer
  const answer = (body ?? {}) as Record<string, unknown>
  const token = typeof answer.access_token === "string" && answer.access_token ? answer.access_token : null
  if (token === null || status < 200 || status >= 300) {
    const error = typeof answer.error === "string" ? answer.error : null
    if (status >= 200 && status < 300 && error === null) throw new Error("an unreadable answer is not a case")
    return { refusal: error !== null && REJECTED.includes(error) ? "credential_rejected" : "upstream_error" }
  }
  if (c.auth.kind !== "oauth2_refresh_token") throw new Error("not a refresh token")
  const headers: Record<string, string> = { authorization: `${c.auth.prefix ?? "Bearer "}${token}` }
  for (const [name, template] of Object.entries(c.headers))
    headers[name.toLowerCase()] = template.replace(/\{([^{}]*)\}/g, (_, setting: string) => {
      const value = c.settingValues[setting]
      if (value === undefined) throw new Error(`no value for setting ${setting}`)
      return value
    })
  const expiresIn = typeof answer.expires_in === "number" ? answer.expires_in : c.auth.expiresInDefault
  if (expiresIn === undefined) throw new Error("no expiry")
  return { headers, expiresAt: c.now + expiresIn }
}

describe("refresh token cases", () => {
  it("should carry a prefix, a token address by setting and a connector header from a setting", () => {
    expect(refreshTokenCases.some((c) => c.auth.kind === "oauth2_refresh_token" && c.auth.prefix !== undefined)).toBe(true)
    expect(refreshTokenCases.some((c) => c.auth.kind === "oauth2_refresh_token" && c.auth.tokenUrls !== undefined)).toBe(true)
    expect(refreshTokenCases.some((c) => Object.values(c.headers).some((v) => v.includes("{")))).toBe(true)
  })

  it.each(refreshTokenCases.map((c) => [c.name, c] as const))("%s: the token request, then what the answer gives", (_name, c) => {
    expect(Object.keys(c.values).sort()).toEqual(c.credential.map((f) => f.name).sort())
    const expected = tokenRequest(c)
    expect({ url: c.tokenRequest.url, authorization: c.tokenRequest.authorization, body: c.tokenRequest.body }).toEqual({
      url: expected.url,
      authorization: expected.authorization,
      body: expected.body,
    })
    expect(outcome(c)).toEqual(c.outcome)
  })
})
