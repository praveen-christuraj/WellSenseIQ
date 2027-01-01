// Bundle with esbuild --bundle --platform=node --format=esm --jsx=automatic --packages=external
// into node_modules/.cache/sow-cost-cover.mjs and run with Node.
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'
import { renderToStaticMarkup } from 'react-dom/server'
import { DailyCostPrintSheet } from '../src/components/daily-cost/DailyCostPrintSheet'

for (const scope of ['drilling', 'completion']) {
  for (const adjusted of [null, '900', '0']) {
    const amount = adjusted ?? '1000'
    const line = {
      cost_group: 'Services', budget_key: 'service:crew', budget_kind: 'service', is_planned: true,
      item_code: 'CREW', item_name: 'Crew', planned: amount, actual_to_date: '450', actual_planned: '450',
    }
    const entry = { cost_date: '2026-10-10', standard_currency: 'USD', afe_id: 'a' }
    const comparison = {
      planned_total: '1000', adjusted_planned_total: adjusted, budget_lines: [line],
      actual_to_date: '450', balance: String(Number(amount) - 450),
    }
    const progress = { scope, planned_days: '9', actual_days: '4.5' }
    const day = { entry, comparison, progress, services: [], consumables: [], tangibles: [], other_expenses: [] }
    const summary = {
      budget_lines: [line], progress: [{ ...progress, planned_days: '10' }],
      totals: { planned: '1000', adjusted_planned: adjusted, adjusted_planned_days: '9', actual: '450', services: '450' },
    }
    for (const reportKind of ['daily', 'well']) {
      const report = { title: 'Crew', days: [day], reportKind, summary: reportKind === 'well' ? summary : null }
      const html = renderToStaticMarkup(<DailyCostPrintSheet report={report} coversOnly preview/>)
      const doc = new JSDOM(html).window.document
      const panel = doc.querySelector('.dcr-overall')
      assert.equal(panel.querySelector('h2').textContent, adjusted == null ? 'AFE vs actual summary' : 'Adjusted AFE vs actual')
      const money = cell => cell.textContent === '-' ? 0 : Number(cell.textContent.replace(/[^0-9.-]/g, ''))
      assert.equal(money(panel.querySelector('.dcr-total td')), Number(amount))
      assert.equal(money(panel.querySelector('tbody tr td')), Number(amount))
      if (adjusted === '900') assert.match(panel.querySelector('p').textContent, /50(?:\.0+)?%/)
      assert.match(doc.querySelector('.dcr-time dd').textContent, /^9(?:\.0+)? days$/)
      assert.equal(Boolean(doc.querySelector('.dcr-completion')), scope === 'completion' && reportKind === 'daily')
      doc.defaultView.close()
    }
  }
}
console.log('12 daily and well cost covers passed')
// The application session timer remains scheduled after static rendering.
process.exit(0)
