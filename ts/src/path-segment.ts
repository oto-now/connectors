// One value placed in the path of a request: the only function that writes it there. A value is validated, then
// percent-encoded; it is refused when it is not one segment: empty or blank, `.` or `..`, holding a `/`, a `\`, a `%`, a
// control character or half a surrogate pair.
//
// The twin of `oto/tools/common/path_segment.py`, which says the two declared forms of a value whose `/` are its own
// (`slashes`): both play the common cases of `connectors/_cases/path_segment.yaml`. A refusal names the argument, never
// its value, which may be personal (an email address).

/**
 * `kept`: the value is a path, its segments encoded one by one. `encoded`: one segment that holds `/`, encoded too, for a
 * service that documents it. `refused`: a `%` or a `\` is admitted and encoded, never a `/`.
 */
export type PathSlashes = "kept" | "encoded" | "refused"

export type PathSegmentOptions = {
  readonly slashes?: PathSlashes
  /** The exact form of the value: a regular expression the whole value matches. */
  readonly pattern?: string
}

/** A value that cannot be placed in a path: nothing was sent. */
export class PathSegmentRefused extends Error {
  override readonly name = "PathSegmentRefused"
}

const BLANK = /^\s*$/
// `\p{Cs}`: half a surrogate pair, which UTF-8 cannot write. `%c2%80` to `%c2%9f`: the control characters U+0080 to U+009F.
const FORBIDDEN = /[\u0000-\u001f\u007f-\u009f]|\p{Cs}|%c2%[89][0-9a-f]/iu
// A segment some server reads as `.` or `..`: it may trim the spaces around it, drop what follows a `;`, or, when it
// decodes twice, end the path at a `?` or a `#`.
const DOT_SEGMENT = /^\s*\.\.?\s*([;?#]|$)/
const ESCAPE = /%([0-7][0-9a-f])/gi

/** The text percent-decoded once, its ASCII escapes only: every character refused is ASCII. */
function decoded(text: string): string {
  return text.replace(ESCAPE, (_whole, hex: string) => String.fromCharCode(Number.parseInt(hex, 16)))
}

function check(text: string, name: string, slashes: PathSlashes | undefined): void {
  if (slashes === undefined && text.includes("%")) throw new PathSegmentRefused(`${name} must not hold a percent sign: give the value exactly as the service returns it, not percent-encoded.`)
  const once = decoded(text)
  for (const read of [text, once, decoded(once)]) {
    if (FORBIDDEN.test(read)) throw new PathSegmentRefused(`${name} must not hold a control character: give the value exactly as the service returns it.`)
    if ((slashes === undefined || slashes === "kept") && read.includes("\\"))
      throw new PathSegmentRefused(`${name} must not hold a backslash: give the value exactly as the service returns it.`)
    if (BLANK.test(read)) {
      const how = slashes === "kept" ? "give the path without a slash at its start or its end, nor two in a row." : "give the one a list or search function returns."
      throw new PathSegmentRefused(`${name} must not be empty: ${how}`)
    }
    if (slashes !== "encoded" && read.includes("/")) {
      const how = slashes === "refused" ? "the service does not say how it reads one here. Give an identifier without a slash, or do it in the service itself." : "give the identifier alone, not a path nor an address."
      throw new PathSegmentRefused(`${name} must not hold a slash: ${how}`)
    }
    if (read.split(/[/\\]/).some((part) => DOT_SEGMENT.test(part)))
      throw new PathSegmentRefused(`${name} must not be '.' or '..', nor hold one as a path segment: give the value exactly as the service returns it.`)
  }
}

/** `value`, a string or an integer, checked and percent-encoded for its place in a path; `name` is the argument. */
export function pathSegment(value: unknown, name: string, options: PathSegmentOptions = {}): string {
  if (typeof value !== "string" && !(typeof value === "number" && Number.isSafeInteger(value)))
    throw new PathSegmentRefused(`${name} must be a text or an integer: give the one a list or search function returns.`)
  const text = String(value)
  const parts = options.slashes === "kept" ? text.split("/") : [text]
  for (const part of parts) check(part, name, options.slashes)
  if (options.pattern !== undefined && !new RegExp(`^(?:${options.pattern})$`, "u").test(text))
    throw new PathSegmentRefused(`${name} does not have the expected form: give the value exactly as the service returns it.`)
  return parts.map(encodeURIComponent).join("/")
}
