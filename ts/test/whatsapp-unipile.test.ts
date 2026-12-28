// La définition générée de `whatsapp_unipile` : la clé est celle de l'hôte, le compte celui de la personne, et les deux
// envois passent par une confirmation.
import { describe, expect, it } from "vitest"
import { whatsappUnipile } from "../src"

describe("whatsapp_unipile definitions", () => {
  it("should hold the API key at the host and cite the account identity in the base URL", () => {
    const connector = whatsappUnipile.connector
    expect(connector.credential).toEqual([{ name: "api_key", label: "Unipile API key", secret: true, holder: "host" }])
    expect(connector.accountIdentity).toEqual({ name: "account_id", label: "WhatsApp account", pattern: "^[A-Za-z0-9_-]{1,64}$" })
    expect(connector.baseUrl).toBe("https://api.unipile.com/v2/{account_id}")
    expect(connector.probe?.function).toBe("whatsapp_unipile.get_me")
  })

  it("should serve the reads outside the act side and confirm both sends", () => {
    for (const fn of [whatsappUnipile.getMe, whatsappUnipile.listChats, whatsappUnipile.listChatMessages, whatsappUnipile.getChat, whatsappUnipile.getPerson, whatsappUnipile.findChatsWithPerson]) expect(fn.act).toBe(false)
    for (const fn of [whatsappUnipile.sendMessage, whatsappUnipile.startConversation]) {
      expect(fn.class).toBe("sensitive")
      expect(fn.act).toBe(true)
      expect(fn.confirm?.summary).toContain("{text}")
    }
  })
})
