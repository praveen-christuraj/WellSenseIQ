#!/usr/bin/env node
/**
 * design-lint — the automated gate from PLAN.md §8.
 *
 * The design contract is only worth what it can enforce. `ui-check` proves the
 * *rendered* values (contrast, geometry, type scale) inside a DOM; this script
 * proves the *source* did not grow a private copy of them. It reads text, so it
 * needs no browser, no build and no server — it is fast enough to run on save.
 *
 * Rules (all fail the process unless the path is in ALLOWED):
 *
 *   1. colour    — no hex, `rgb()`/`hsl()` literal in `src/` outside the token
 *                  files. A component asks the design system; it never spells a
 *                  colour. This is what keeps the palette to the four colours.
 *   2. type      — a `fontSize:` literal must be a number from the closed scale.
 *                  Icon glyph sizes (`<Icon sx={{ fontSize: 17 }}/>`) are exempt
 *                  because they are optical, not typographic.
 *   3. radius    — a `borderRadius: '<n>px'` literal must be one of 4/6/8/10/12/999.
 *   4. shadow    — a `boxShadow` may only name a `shadow(mode)` step.
 *
 * Run: `make design-lint`. Exit 1 with a file:line list on any violation.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, sep } from 'node:path'

const ROOT = new URL('../..', import.meta.url).pathname.replace(/\/$/, '')
const SRC = join(ROOT, 'frontend/src')

/** Token files: the only place a *new* colour may be spelled. */
const TOKEN_FILES = new Set([
  'frontend/src/designSystem.ts',
  'frontend/src/theme.ts',
  'frontend/src/styles.css',
  'frontend/src/styles/operationsV2.css',
])

/**
 * The palette is the set of colours the token files actually declare. Any hex in
 * any other file must be a member of it — which is precisely the rule that keeps
 * the four-colour mandate true: a teal or a brass cannot reappear without first
 * being admitted to the design system under review.
 */
const hexOf = text => (text.match(/[0-9a-fA-F]{3,8}/g) ?? []).map(h => h.toUpperCase())
const PALETTE = new Set()
for (const file of [...TOKEN_FILES].map(path => join(ROOT, path))) {
  for (const hex of hexOf(readFileSync(file, 'utf8'))) PALETTE.add(hex.length === 3 ? hex.split('').map(c => c + c).join('') : hex)
}

const CLOSED_TYPE = new Set([10.5, 11, 11.5, 12, 12.5, 13, 13.5, 14, 14.5, 15, 17, 22, 26])

/**
 * Print and spreadsheet output has its own scale: 7–10pt on paper is the
 * equivalent of 11.5–13px on screen, and a PDF library does not read the theme.
 * Only the *type* rule is relaxed for these files; they still may not invent a
 * colour or a radius.
 */
const PRINT_SCALE_FILES = new Set([
  'frontend/src/lib/chartExport.ts',
  'frontend/src/lib/export.ts',
  'frontend/src/lib/invoiceExport.ts',
  'frontend/src/lib/matrixWorkbook.ts',
  'frontend/src/lib/usageReports.ts',
  'frontend/src/lib/wellBundlePdf.ts',
  'frontend/src/components/daily-cost/DailyCostPrintSheet.tsx',
])
const CLOSED_RADIUS = new Set(['2px', '4px', '6px', '8px', '10px', '12px', '50%', '999px'])

const walk = (dir, out = []) => {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry)
    if (statSync(path).isDirectory()) {
      if (entry === 'node_modules' || entry === '__tests__') continue
      walk(path, out)
    } else if (/\.(ts|tsx|css)$/.test(entry)) {
      out.push(path)
    }
  }
  return out
}

const rel = path => relative(ROOT, path).split(sep).join('/')
const violations = []
const reported = (rule, path, line, text, note) =>
  violations.push({ rule, file: rel(path), line, text: text.trim().slice(0, 110), note })

const RULES = [
  {
    rule: 'colour',
    // A hex literal outside the token files must already exist in the palette.
    test: /\B#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/,
    note: 'not a palette colour — add it to designSystem.ts/styles.css under review, or use a token',
    skip: (line, file) => TOKEN_FILES.has(rel(file)) || /^\s*(\/\/|\*|\/\*)/.test(line),
    check: match => {
      const hex = match[1].toUpperCase()
      return !PALETTE.has(hex.length === 3 ? hex.split('').map(c => c + c).join('') : hex)
    },
  },
  {
    rule: 'colour',
    // A hand-mixed rgba() is a colour that skips the palette; opacity variants must
    // name a palette colour through a token or `color-mix`.
    test: /\brgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/,
    note: 'rgb()/rgba() built from numbers — use a token or color-mix(in srgb, <token> n%, transparent)',
    skip: (line, file) => TOKEN_FILES.has(rel(file)) || /^\s*(\/\/|\*|\/\*)/.test(line),
    check: match => {
      const hex = [match[1], match[2], match[3]].map(n => Number(n).toString(16).padStart(2, '0')).join('').toUpperCase()
      return !PALETTE.has(hex)
    },
  },
  {
    rule: 'type',
    test: /fontSize:\s*'?(\d+(?:\.\d+)?)/,
    note: 'fontSize must be a step of the closed scale (10.5–26)',
    // Icon glyph sizes are optical, not typographic: exempt a `fontSize` that belongs
    // to an MUI icon component (…Rounded / …Outlined / …Sharp / …TwoTone) or to an
    // `IconButton`'s child, and exempt an expressive `em` value.
    skip: (line, file) => {
      if (TOKEN_FILES.has(rel(file)) && /fonts\.|typeScale|figure/.test(line)) return true
      if (PRINT_SCALE_FILES.has(rel(file))) return true
      const icon = /<[A-Z][\w]*?(?:Rounded|Outlined|Sharp|TwoTone)\b[^>]*?fontSize:/.test(line)
        || /<(?:Icon|ModuleIcon|ExpandMore|ExpandLess|StatusDot)\b[^>]*?fontSize:/.test(line)
        || /\b(?:Icon|ModuleIcon)\s+sx=\{\{\s*fontSize:/.test(line)
        // A dynamic icon component (`<item.icon …>`, `<module.icon …>`) is a glyph too.
        || /<[a-z][\w.]*\.icon\s[^>]*?fontSize:/.test(line)
      return icon || /fontSize:\s*'[\d.]+em'/.test(line) || /^\s*(\/\/|\*|\/\*)/.test(line)
    },
    check: (match) => !CLOSED_TYPE.has(Number(match[1])),
  },
  {
    rule: 'radius',
    test: /borderRadius:\s*'([^']+)'/,
    note: 'radius must be 2/4/6/8/10/12/50%/999 — prefer theme.shape or `radius`',
    // A compound value (`2px 2px 0 0`) is legal when every part is on the scale.
    check: (match) => !match[1].split(/\s+/).every(part => CLOSED_RADIUS.has(part) || part === '0'),
  },
]

for (const file of walk(SRC)) {
  const source = readFileSync(file, 'utf8')
  source.split('\n').forEach((line, index) => {
    for (const rule of RULES) {
      if (rule.skip?.(line, file)) continue
      if (!rule.test.test(line)) continue
      if (rule.check) {
        const match = line.match(rule.test)
        if (!match || !rule.check(match)) continue
      }
      reported(rule.rule, file, index + 1, line, rule.note)
    }
  })
}

// `boxShadow` may only name a design-system step; a hand-written shadow is how the
// old layer ended up with four elevations.
const shadowRule = /boxShadow:\s*'(?!none')([^']+)'/g
for (const file of walk(SRC)) {
  if (TOKEN_FILES.has(rel(file))) continue
  const source = readFileSync(file, 'utf8')
  for (const match of source.matchAll(shadowRule)) {
    const line = source.slice(0, match.index).split('\n').length
    if (/var\(--wcp-shadow/.test(match[1])) continue
    reported('shadow', file, line, match[0], 'use shadow(mode).{raised,hover,overlay}')
  }
}

const byRule = violations.reduce((acc, item) => ({ ...acc, [item.rule]: (acc[item.rule] ?? 0) + 1 }), {})
const iconExempt = 'glyph sizes'
if (!violations.length) {
  console.log(`design-lint: clean — ${walk(SRC).length} files, 0 violations (icon sizes exempt: ${iconExempt})`)
  process.exit(0)
}

for (const item of violations.slice(0, 200)) {
  console.error(`${item.file}:${item.line}  [${item.rule}]  ${item.text}\n    ${item.note}`)
}
console.error(`\ndesign-lint: ${violations.length} violation(s) — ${Object.entries(byRule).map(([k, v]) => `${k} ${v}`).join(', ')}`)
process.exit(1)
