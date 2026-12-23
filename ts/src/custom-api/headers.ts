// The headers a connector's configuration never sets: they route the request or frame it. The Python twin is
// `oto/tools/common/request_headers.py`; the names both must judge alike are the `header_names` of
// `connectors/_cases/custom_api.yaml`.

/** Where the request goes, or who relays it. */
const ROUTING = [
  "host",
  "x-host",
  "forwarded",
  "x-forwarded",
  "via",
  "x-real-ip",
  "x-rewrite-url",
  "x-http-method",
  "x-http-method-override",
  "x-method-override",
]
const ROUTING_FAMILIES = ["x-forwarded-", "x-original-", "proxy-", ":"]
/** How the request is framed: the HTTP library writes those itself. */
const FRAMING = ["transfer-encoding", "content-length", "connection", "keep-alive", "te", "trailer", "upgrade"]

/** True for a header that routes or frames the request, whatever its case, `_` read as `-` (as servers do). `Cookie` is
 * not one: an API may expect its key there. */
export function reservedHeader(name: string): boolean {
  const low = name.trim().toLowerCase().replaceAll("_", "-")
  return ROUTING.includes(low) || FRAMING.includes(low) || ROUTING_FAMILIES.some((family) => low.startsWith(family))
}
