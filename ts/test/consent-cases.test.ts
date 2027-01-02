// Les cas communs d'un consentement (`src/consent-cases.ts`, sortis par la fabrique de `connectors/_cases/consent.yaml`) :
// des données que le paquet de l'hôte joue contre son moteur. Ici, leur cohérence : ce qui part suit ce que l'`auth` déclare.
import { describe, expect, it } from "vitest"
import { accessCases, consentCases, consentInputs, refusedConsents } from "../src/consent-cases"

describe("consent cases", () => {
  it.each(consentCases.map((c) => [c.name, c] as const))("%s: each request follows what the auth declares", (_name, { auth, scope, exchange, renew, revoke }) => {
    const sent = [
      [exchange, auth.tokenRequest, auth.tokenHeaders, auth.clientAuth],
      [renew, auth.tokenRequest, auth.tokenHeaders, auth.clientAuth],
      ...(revoke && auth.revoke ? [[revoke, auth.revoke.request, auth.revoke.headers, auth.revoke.clientAuth] as const] : []),
    ] as const
    for (const [request, shape, headers, client] of sent) {
      expect(request.headers["content-type"]).toBe(shape === "json" ? "application/json" : "application/x-www-form-urlencoded")
      for (const [name, value] of Object.entries(headers ?? {})) expect(request.headers[name.toLowerCase()]).toBe(value)
      expect("authorization" in request.headers).toBe(client === "basic")
      expect(request.body.client_secret).toBe(client === "body" ? consentInputs.clientSecret : undefined)
    }
    expect(scope).toBe(auth.noScopes ? null : auth.scopes?.join(auth.scopeSeparator ?? " "))
  })

  it("should carry what the host must refuse, and both ends of an account that retained no access", () => {
    expect(refusedConsents.filter((r) => r.host).length).toBeGreaterThan(0)
    expect(new Set(accessCases.filter((a) => a.retained === null).map((a) => a.opens))).toEqual(new Set(["key", null]))
  })
})
