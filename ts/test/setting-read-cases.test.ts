// Les cas communs d'un réglage lu avec la clé (`src/setting-read-cases.ts`, sortis par la fabrique de
// `connectors/_cases/setting_read.yaml`), et la lecture que déclare la description générée qui l'emploie.
import { expect, it } from "vitest"
import { connector as payfit } from "../src/payfit"
import { settingReadCases as cases } from "../src/setting-read-cases"

it("should give each answer a value or a refusal, never both", () => {
  for (const { name, value, refusal } of cases.answers) expect((value === undefined) !== (refusal === undefined), name).toBe(true)
})

it("should send the key only where the setting says", () => {
  expect(cases.setting).toMatchObject({ type: "text", readFrom: { method: cases.request.method, url: cases.request.url } })
  expect(cases.request.url).not.toContain(cases.credential.api_key)
})

it("should carry the read of the connector", () => {
  expect(payfit.settings).toMatchObject([{ name: "company_id", readFrom: { url: "https://oauth.payfit.com/introspect", body: { token: "api_key" }, require: { active: true }, path: "company_id" } }])
})
