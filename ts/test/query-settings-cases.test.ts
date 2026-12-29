// Les cas communs d'un réglage du compte en query (`src/query-settings-cases.ts`, sortis par la fabrique de
// `connectors/_cases/query_settings.yaml`) : des données que le paquet de l'hôte joue contre son moteur. Ici, leur forme.
import { describe, expect, it } from "vitest"
import { connectors } from "../src"
import { connector, querySettingCases, querySettingRefusals, querySettingRefusedFunctions, querySettingUnsentCalls } from "../src/query-settings-cases"
import type { ConnectorFunction } from "../src/types"

const caseFunctions: readonly ConnectorFunction[] = connector.functions
const settings = connector.settings.map((setting) => setting.name) as string[]

describe("query settings cases", () => {
  it("should stay out of the index: test data, not a connector a host declares", () => {
    expect(connectors.map((c) => c.name)).not.toContain(connector.name)
  })

  it("should name the three refusals of rule 39, each with a refused function", () => {
    expect([...querySettingRefusals]).toEqual(["query_setting_undeclared", "query_setting_url", "query_setting_twice"])
    expect(new Set(querySettingRefusedFunctions.map((r) => r.refusal))).toEqual(new Set(querySettingRefusals))
  })

  it("should cite declared settings only, out of the input schema", () => {
    for (const fn of caseFunctions)
      for (const setting of Object.values(fn.request.querySettings ?? {})) {
        expect(settings).toContain(setting)
        expect(Object.keys(fn.schema.properties ?? {})).not.toContain(setting)
      }
  })

  it.each(querySettingCases.map((c) => [c.name, c] as const))("%s: one request per answer", (_name, c) => {
    expect(connector.functions).toContain(c.function)
    expect(c.requests).toHaveLength(c.answers.length)
  })

  it.each(querySettingUnsentCalls.map((u) => [u.name, u] as const))("%s: names a declared setting", (_name, u) => {
    expect(settings).toContain(u.setting)
  })

  it.each(querySettingRefusedFunctions.map((r) => [r.name, r] as const))("%s: outside the connector", (_name, r) => {
    expect(connector.functions).not.toContain(r.function)
    expect(r.function.request.querySettings).toBeDefined()
  })
})
