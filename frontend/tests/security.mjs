// Run with npm run test:security. Exercise the actual TypeScript module without a test framework.
import assert from 'node:assert/strict'
import { readFile, writeFile, mkdir, unlink } from 'node:fs/promises'
import ts from 'typescript'

const generated = new URL('../node_modules/.cache/security-export.mjs', import.meta.url)
const generatedPrint = new URL('../node_modules/.cache/printText.mjs', import.meta.url)
await mkdir(new URL('.', generated), { recursive: true })
const transpile = source => ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText
// export.ts imports printText.ts without a file extension, which Node's ESM
// resolver rejects. Transpile both modules and point the emitted import at the
// generated sibling so the harness runs the real source, not a copy.
await writeFile(generatedPrint, transpile(
  await readFile(new URL('../src/lib/printText.ts', import.meta.url), 'utf8'),
))
const source = await readFile(new URL('../src/lib/export.ts', import.meta.url), 'utf8')
await writeFile(generated, transpile(source).replace(
  /(\.\.?\/[\w./-]*printText)(?!\.mjs)/g, '$1.mjs',
))
try {
  const toolkit = await import(generated.href)
  for (const value of ['=SUM(A1)', '+cmd', '-cmd', '@SUM(A1)', '  =cmd', '\t=cmd', '\rtext', '\ntext']) {
    assert.equal(toolkit.spreadsheetText(value), "'" + value)
  }
  assert.equal(toolkit.spreadsheetText('ordinary text'), 'ordinary text')
  let output
  const original = URL.createObjectURL
  URL.createObjectURL = blob => { output = blob; return 'blob:test' }
  globalThis.document = { createElement: () => ({ click() {} }) }
  toolkit.exportCsv('test.csv', [{ text: ' =HYPERLINK("evil")' }], [{ header: '+header', value: r => r.text }])
  assert.equal(await output.text(), "'+header\r\n\"' =HYPERLINK(\"\"evil\"\")\"")
  toolkit.exportCostFindingsCsv([
    { finding: '  =cmd', amount: -12.5, detail: 'Δ,"note"\nline', date: '2026-12-05' },
    { finding: '\t+cmd', amount: '-cmd', date: null },
  ], ['finding', 'amount', 'detail', 'date'].map(key => ({ key, label: key })))
  assert.equal(await output.text(), [
    'finding,amount,detail,date',
    "'  =cmd,-12.5,\"Δ,\"\"note\"\"\nline\",2026-12-05",
    "'\t+cmd,'-cmd,,",
  ].join('\r\n'))
  URL.createObjectURL = original
  const csv = { name: 'test.csv', size: 100, text: async () => 'Name,Notes\r\n"A,B","Line 1\nLine 2"' }
  const parsed = await toolkit.parseImportFile(csv)
  assert.deepEqual(parsed.headers, ['Name', 'Notes'])
  assert.deepEqual(parsed.rows, [{ Name: 'A,B', Notes: 'Line 1\nLine 2' }])
  await assert.rejects(toolkit.parseImportFile({ name: 'large.xlsx', size: 11 * 1024 * 1024 }), /10 MiB/)
  await assert.rejects(toolkit.parseImportFile({ name: 'old.xls', size: 12 }), /xlsx or .csv/)
  await assert.rejects(toolkit.parseImportFile({ name: 'many.csv', size: 100, text: async () => 'Header\n' + 'row\n'.repeat(10001) }), /10,000 rows/)

  // Verify formulas are literal text in the replacement writer and XML/HTML characters round-trip.
  const { default: writeXlsxFile } = await import('write-excel-file/node')
  const { readSheet } = await import('read-excel-file/node')
  const values = ['=1+1', '@SUM(A1)', '<script>alert(1)</script>', 'A & B', '123']
  const buffer = await writeXlsxFile([values.map(value => ({ type: String, value }))]).toBuffer()
  assert.deepEqual(await readSheet(buffer), [values])
  const { unzipSync, strFromU8 } = await import('fflate')
  const workbookFiles = unzipSync(buffer)
  assert.doesNotMatch(strFromU8(workbookFiles['xl/worksheets/sheet1.xml']), /<f[ >]/)
  toolkit.validateWorkbookZip(buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength))
  assert.throws(() => toolkit.validateWorkbookZip(new ArrayBuffer(20)), /directory is invalid/)
  const bomb = new Uint8Array(46 + 22)
  const view = new DataView(bomb.buffer)
  view.setUint32(0, 0x02014b50, true)
  view.setUint32(24, 60 * 1024 * 1024, true)
  view.setUint32(46, 0x06054b50, true)
  view.setUint16(46 + 8, 1, true); view.setUint16(46 + 10, 1, true)
  view.setUint32(46 + 12, 46, true)
  assert.throws(() => toolkit.validateWorkbookZip(bomb.buffer), /safe processing limits/)
  console.log('Security export/import checks passed (formulas, CSV quoting, limits, XLSX text round trip).')
} finally {
  await Promise.all([unlink(generated), unlink(generatedPrint)])
}

// Exercise real auth module state with no Web Locks or BroadcastChannel.
// Each distinct ESM URL represents a fresh tab/reload sharing only storage.
const authUrl = new URL('../node_modules/.cache/security-api.mjs', import.meta.url)
await writeFile(authUrl, transpile(await readFile(new URL('../src/lib/api.ts', import.meta.url), 'utf8')))
try {
  const storage = new Map()
  Object.defineProperty(globalThis, 'localStorage', { value: {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
    removeItem: key => storage.delete(key),
  } })
  Object.defineProperty(globalThis, 'BroadcastChannel', { value: undefined })
  Object.defineProperty(globalThis, 'navigator', { value: {} })
  globalThis.window = new EventTarget()
  let offline = false
  const calls = []
  let complete
  globalThis.fetch = async path => {
    calls.push(path)
    if (offline) throw new Error('offline')
    if (path.endsWith('/refresh')) return new Promise(resolve => { complete = resolve })
    if (path.endsWith('/logout')) return new Response(null, { status: 204 })
    return Response.json({ access_token: 'fresh' })
  }
  const auth = await import(authUrl.href)
  const inflight = auth.restoreSession()
  await new Promise(resolve => setTimeout(resolve, 10))
  offline = true
  await auth.signOut()
  complete(Response.json({ access_token: 'late' }))
  assert.equal(await inflight, false)
  assert.equal(auth.getAccessToken(), null)
  const reload = await import(authUrl.href + '?reload')
  assert.equal(await reload.restoreSession(), false)
  assert.equal(calls.filter(path => path.endsWith('/refresh')).length, 1)
  offline = false
  await reload.signIn('{}')
  assert.equal(reload.getAccessToken(), 'fresh')
  assert.deepEqual(calls.slice(-2), ['/api/v1/auth/logout', '/api/v1/auth/login'])
  assert(![...storage.values()].includes('fresh'))
  const attempts = []
  globalThis.fetch = async (path, request) => {
    attempts.push([path, request.headers['X-Export-Key'], request.body])
    if (attempts.length === 1) throw new Error('lost acknowledgement')
    return new Response(null, { status: 204 })
  }
  const submit = () => reload.api('/invoice-processing/export-audit', {
    method: 'POST', silent: true, body: JSON.stringify({ module: 'unified_register', format: 'csv', record_count: 4 }),
  })
  const failure = await submit().catch(error => error)
  await failure.retryReceipt()
  await submit()
  assert.match(attempts[0][1], /^[0-9a-f]{32}$/)
  assert.deepEqual(attempts[0], attempts[1])
  assert.notEqual(attempts[1][1], attempts[2][1])
  console.log('Export retry reused the original key and body. A separate export received a new key.')
  console.log('Session checks passed (late refresh, offline sign-out, reload and retry).')
} finally {
  await unlink(authUrl)
}
