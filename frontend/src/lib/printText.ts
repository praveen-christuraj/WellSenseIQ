/**
 * Print-text hygiene for every PDF this application produces.
 *
 * **Why this module exists.** jsPDF draws with the standard 14 PDF fonts
 * (Helvetica and friends), and those fonts are embedded with `WinAnsiEncoding`.
 * A character inside WinAnsi is written as one byte and drawn with the correct
 * advance width. A character **outside** WinAnsi — an arrow `→`, `≥`, `Ω`, a
 * prime `′`, `℃`, `≡`, `∅` — makes jsPDF emit a two-byte UTF-16BE string and
 * switch the run to the symbol font. Two things happen at once:
 *
 * 1. the glyph is drawn from a font that does not have it, so it appears as a
 *    stray `!’`; and
 * 2. every glyph in that run is measured against the wrong font, so the
 *    surrounding words are spaced by the symbol metrics — `submi tted`,
 *    `dr i l l ing`.
 *
 * Every PDF text run therefore goes through :func:`printable` first. The result
 * contains only WinAnsi characters, so no run can silently switch fonts and no
 * table cell is measured against the wrong metrics.
 *
 * **WinAnsi is kept, not flattened.** `·` (U+00B7), `°`, `—`, `–`, `…`, curly
 * quotes, `±`, `×`, `÷`, `²`, `³`, `µ`, `¼`, `½`, `§`, `£`, `Ø` are all WinAnsi
 * and render correctly, so they are preserved exactly. Only the characters that
 * cannot be drawn are transliterated, and each replacement reads the same:
 *
 * | In | Out | Note |
 * | --- | --- | --- |
 * | `→` `➜` `⇒` | `->` | a depth or period range |
 * | `←` `⇐` | `<-` | |
 * | `↔` `⇔` | `<->` | |
 * | `≥` `≤` `≠` `≈` `±` | `>=` `<=` `!=` `~=` `+/-` | `±` itself is WinAnsi, kept |
 * | `Ω` `μ` `µ` `Ø` `∅` | `ohm` `u` `u` `dia` `dia` | |
 * | `′` `″` | `'` `"` | |
 * | `℃` `℉` | `degC` `degF` | |
 * | `≡` `≅` | `=` `~=` | |
 * | `∙` `⋅` `‧` | `-` | |
 * | NBSP, thin space, zero-width | space / nothing | never a missing glyph |
 *
 * Anything else above U+00FF is transliterated by NFD then stripped of combining
 * marks (`é` → `e`), and whatever remains is replaced with `?` — visibly wrong in
 * a proof rather than invisibly corrupt in a run.
 */

/** WinAnsi code points 0x80–0x9F (CP1252's typographic block) plus Latin-1. */
const WINANSI_SPECIALS = new Set([
  0x20ac, 0x201a, 0x0192, 0x201e, 0x2026, 0x2020, 0x2021, 0x02c6, 0x2030,
  0x0160, 0x2039, 0x0152, 0x017d, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022,
  0x2013, 0x2014, 0x02dc, 0x2122, 0x0161, 0x203a, 0x0153, 0x017e, 0x0178,
])

const DIRECT: Record<string, string> = {
  // Arrows: the characters that caused the reported `!’` and the broken spacing.
  '\u2192': '->', '\u279c': '->', '\u21d2': '->', '\u27f6': '->', '\u21a6': '->', '\u27a1': '->',
  '\u2190': '<-', '\u21d0': '<-', '\u27f5': '<-', '\u2b05': '<-',
  '\u2194': '<->', '\u21d4': '<->', '\u27f7': '<->',
  '\u2191': '^', '\u2193': 'v', '\u21b5': '[enter]',
  // Comparisons and maths.
  '\u2265': '>=', '\u2264': '<=', '\u2260': '!=', '\u2248': '~=', '\u2245': '~=',
  '\u2261': '=', '\u226a': '<<', '\u226b': '>>', '\u221a': 'sqrt',
  // Units and symbols.
  '\u00b5': 'u', '\u03bc': 'u', '\u03a9': 'ohm', '\u00d8': 'dia', '\u2205': 'dia',
  '\u2032': "'", '\u2033': '"', '\u2103': 'degC', '\u2109': 'degF',
  '\u2219': '-', '\u22c5': '-', '\u2027': '-', '\u2212': '-',
  '\u00bd': '1/2', '\u00bc': '1/4', '\u00be': '3/4', '\u2153': '1/3', '\u2154': '2/3',
  '\u00b2': '2', '\u00b3': '3', '\u00b9': '1',
  // Invisible and spacing characters.
  '\u00a0': ' ', '\u2007': ' ', '\u202f': ' ', '\u2009': ' ', '\u200a': ' ', '\u2002': ' ',
  '\u2003': ' ', '\u2004': ' ', '\u2005': ' ', '\u2006': ' ', '\u2008': ' ',
  '\u200b': '', '\u200c': '', '\u200d': '', '\ufeff': '',
  '\t': '    ', '\r': '', '\n': ' ',
}

/** True when the standard PDF fonts can draw this character with their own metrics. */
export function isPrintSafeChar(char: string): boolean {
  const code = char.codePointAt(0) ?? 0
  if (code === 0x20 || (code >= 0x21 && code <= 0x7e)) return true      // printable ASCII
  if (code >= 0xa0 && code <= 0xff) return true                          // Latin-1 = WinAnsi
  return WINANSI_SPECIALS.has(code)
}

/**
 * Return `value` as text the standard PDF fonts can draw with correct metrics.
 *
 * Idempotent: running it twice yields the same string. `null`/`undefined` become
 * `-` so a missing value is a visible hyphen rather than a blank that looks like
 * a rendering fault, and `''` stays empty so a deliberately blank cell is blank.
 */
export function printable(value: unknown): string {
  if (value === null || value === undefined) return '-'
  const text = typeof value === 'string' ? value : String(value)
  if (!text) return ''
  let out = ''
  for (const char of text) {
    if (isPrintSafeChar(char)) {
      out += char
      continue
    }
    const direct = DIRECT[char]
    if (direct !== undefined) {
      out += direct
      continue
    }
    // Letters outside Latin-1 (Cyrillic, Greek words, accented Latin Extended-A):
    // strip the combining mark so the base letter survives.
    const folded = char.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    if (folded && [...folded].every(isPrintSafeChar)) {
      out += folded
      continue
    }
    // A genuine unknown: keep a visible marker and let the text continue.
    out += '?'
  }
  // Collapse the runs of spaces a replacement can create; never at the edges.
  return out.replace(/ {3,}/g, '  ').trim()
}

/** Same contract, but an empty value keeps the em-dash meaning of "not recorded". */
export function printableValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '-'
  return printable(value)
}

/**
 * A multi-line field (a narrative, an HSE note) reduced to one printable block:
 * blank lines preserved as paragraph breaks, everything else transliterated.
 */
export function printableBlock(value: unknown): string {
  if (value === null || value === undefined) return ''
  return String(value)
    .split(/\r?\n/)
    .map(line => printable(line))
    .join('\n')
}

/** True when every character can be drawn by the standard PDF fonts. */
export function isPrintSafe(value: string): boolean {
  return [...value].every(isPrintSafeChar)
}

/** Backwards-compatible alias used by the earlier check. */
export const isAsciiSafe = isPrintSafe

/**
 * Cheap guard used by the export path and by tests: return the first offending
 * string in a structure, or `null`.
 */
export function firstUnsafeText(value: unknown, path = ''): string | null {
  if (typeof value === 'string') {
    return isPrintSafe(value) ? null : `${path || '<root>'}: ${JSON.stringify(value.slice(0, 120))}`
  }
  if (Array.isArray(value)) {
    for (let index = 0; index < value.length; index += 1) {
      const found = firstUnsafeText(value[index], `${path}[${index}]`)
      if (found) return found
    }
    return null
  }
  if (value && typeof value === 'object') {
    for (const [key, child] of Object.entries(value as Record<string, unknown>)) {
      const found = firstUnsafeText(child, path ? `${path}.${key}` : key)
      if (found) return found
    }
  }
  return null
}
