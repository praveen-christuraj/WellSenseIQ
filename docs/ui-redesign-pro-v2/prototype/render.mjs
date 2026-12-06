/**
 * Render the v2 artboards to PNG.
 *
 *   cd docs/ui-redesign-pro-v2/prototype
 *   npm install            # satori + resvg only; not app dependencies
 *   node render.mjs        # → ../assets/*.png
 *
 * Satori lays the tree out and paints it to SVG; resvg rasterises. Text is
 * rendered with real Inter (weights 400/500/600/700) so the artboards measure
 * like the product renders, not like a mock-up in a default sans.
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import satori from 'satori'
import { Resvg } from '@resvg/resvg-js'

const here = path.dirname(fileURLToPath(import.meta.url))
const font = (f) => fs.readFileSync(path.join(here, 'fonts', f))
const fonts = [
  { name: 'Inter', data: font('Inter_400Regular.ttf'), weight: 400, style: 'normal' },
  { name: 'Inter', data: font('Inter_500Medium.ttf'), weight: 500, style: 'normal' },
  { name: 'Inter', data: font('Inter_600SemiBold.ttf'), weight: 600, style: 'normal' },
  { name: 'Inter', data: font('Inter_700Bold.ttf'), weight: 700, style: 'normal' },
]
/* Charts and icon sets are emitted as nested SVG images. satori converts its own
 * text to paths, but nested SVGs keep real <text>, so resvg needs the same fonts
 * at raster time or every label inside a chart silently disappears. */
const resvgFonts = {
  fontFiles: ['Inter_400Regular.ttf', 'Inter_500Medium.ttf', 'Inter_600SemiBold.ttf', 'Inter_700Bold.ttf']
    .map(f => path.join(here, 'fonts', f)),
  loadSystemFonts: false,
  defaultFontFamily: 'Inter',
}

const BOARDS = fs.readdirSync(path.join(here, 'boards')).filter(f => f.endsWith('.js')).sort()
const only = process.argv[2]
const outDir = path.join(here, '..', 'assets')
fs.mkdirSync(outDir, { recursive: true })

for (const file of BOARDS) {
  const name = file.replace(/\.js$/, '')
  if (only && !name.includes(only)) continue
  const mod = await import(path.join(here, 'boards', file))
  for (const mode of mod.modes ?? ['light', 'dark']) {
    const tree = mod.default(mode)
    const width = mod.width ?? 1600
    const height = (mod.heights ?? {})[mode] ?? mod.height ?? 1120
    const started = Date.now()
    const svg = await satori(tree, { width, height, fonts })
    const png = new Resvg(svg, { fitTo: { mode: 'zoom', value: 1.5 }, font: resvgFonts }).render().asPng()
    const target = path.join(outDir, `${name}-${mode}.png`)
    fs.writeFileSync(target, png)
    console.log(`${name}-${mode}.png  ${width}×${height}  ${(png.length / 1024).toFixed(0)}kB  ${Date.now() - started}ms`)
  }
}
