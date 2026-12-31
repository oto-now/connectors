// Les cas communs de l'hôte d'un réglage `url` (`src/setting-host-cases.ts`, sortis par la fabrique de
// `connectors/_cases/setting_host.yaml`), et l'adresse de connexion dans la description générée qui les emploie.
import { expect, it } from "vitest"
import { connector as salesforce } from "../src/salesforce"
import { settingHostCases as cases } from "../src/setting-host-cases"

const admits = (value: string) => value.startsWith("https://") && new RegExp(`^(?:${cases.host})$`).test(value.slice("https://".length))

it("should tell the accepted hosts from the refused ones by the pattern alone", () => {
  for (const { name, value } of cases.accepted) expect(admits(value), name).toBe(true)
  for (const { name, value } of cases.refused) expect(admits(value), name).toBe(false)
})

it("should carry the pattern and the login address of the connector", () => {
  expect(salesforce.settings).toMatchObject([{ type: "url", host: cases.host }])
  const [setting] = salesforce.settings ?? []
  const auth = salesforce.auth as { authorizeUrl: string; tokenUrl: string; identity: { url: string; organization: string }; revoke: { url: string } }
  for (const address of [auth.authorizeUrl, auth.tokenUrl, auth.identity.url, auth.revoke.url]) expect(address.startsWith(`{${setting?.name}}/`), address).toBe(true)
  expect(auth.identity.organization).toBe("organization_id")
})
