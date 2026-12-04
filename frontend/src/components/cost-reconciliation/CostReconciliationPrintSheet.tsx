import { useEffect, useState } from 'react'
import { createPortal, flushSync } from 'react-dom'
import { APP_NAME } from '../../lib/appInfo'
import { watNowFormatted } from '../../lib/time'
import {
  fmtMoney,
  fmtSignedMoney,
  INVOICE_STAGE_LABELS,
  MODE_LABELS,
  type CostReconciliationWorkspaceOut,
} from '../../lib/costReconciliation'

export function CostReconciliationPrintSheet({
  workspace,
}: {
  workspace: CostReconciliationWorkspaceOut | null
}) {
  if (!workspace) return null
  const k = workspace.kpis
  const cur = k.standard_currency
  const visibleItems = workspace.items.filter(item => !item.mud_managed)

  return createPortal(
    <article className="afe-print-sheet cost-recon-print-sheet" aria-hidden="true">
      <header className="ps-titlebar">
        <div className="ps-title">
          <div className="ps-eyebrow">{APP_NAME} · Daily Cost Management</div>
          <h1>Services &amp; Consumables Cost Reconciliation</h1>
        </div>
        <div className="ps-titlemeta">
          <strong className="ps-titlecode">{workspace.well_code} — {workspace.well_name}</strong>
          <span>{workspace.rig_code ? `${workspace.rig_code} · ` : ''}{workspace.afe_code || 'All AFEs'} · {workspace.scope}</span>
          <span className="ps-printed">Printed {watNowFormatted()}</span>
        </div>
      </header>

      <table className="ps-meta">
        <tbody>
          <tr>
            <th>Effective AFE</th>
            <td className="num">{fmtMoney(k.effective_afe_total, cur)}</td>
            <th>Recorded actual cost</th>
            <td className="num">{fmtMoney(k.recorded_total, cur)}</td>
          </tr>
          <tr>
            <th>Mud reconciliation adj.</th>
            <td className="num">{fmtSignedMoney(k.mud_reconciliation_adjustment, cur)}</td>
            <th>Services &amp; Consumables adj.</th>
            <td className="num">{fmtSignedMoney(k.cost_reconciliation_adjustment, cur)}</td>
          </tr>
          <tr>
            <th>Final reconciled cost</th>
            <td className="num"><strong>{fmtMoney(k.final_reconciled_total, cur)}</strong></td>
            <th>Remaining AFE balance</th>
            <td className="num"><strong>{fmtMoney(k.afe_balance_reconciled, cur)}</strong></td>
          </tr>
          <tr>
            <th>Reconciled items</th>
            <td>{k.reconciled_items} of {k.total_items} ({k.finalized_items} finalized · {k.draft_items} draft)</td>
            <th>Proforma pending</th>
            <td>{k.proforma_pending_items} · Drafts {workspace.include_draft ? 'included' : 'excluded'}</td>
          </tr>
        </tbody>
      </table>

      <p className="ps-note">
        Non-destructive reconciliation overlay: submitted daily cost sheets remain untouched. All Mud Chemicals (planned and unplanned sections) are reconciled separately in Mud Cost Analysis.
      </p>

      {visibleItems.length > 0 ? (
        <table className="ps-table">
          <thead>
            <tr>
              <th>Group / Category</th>
              <th>Item</th>
              <th>Section / Bucket</th>
              <th className="num">AFE Plan ({cur})</th>
              <th className="num">Recorded ({cur})</th>
              <th>Mode</th>
              <th className="num">Reconciled ({cur})</th>
              <th className="num">Adjustment ({cur})</th>
              <th>Stage / Invoice</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {visibleItems.map(item => {
              const rec = item.reconciliation
              return (
                <tr key={item.target_signature}>
                  <td>{item.cost_group === 'Services' ? (item.service_group || 'Services') : item.consumable_category}</td>
                  <td>
                    <strong>{item.item_name}</strong>
                    {item.item_code ? <div className="ps-sub">{item.item_code}</div> : null}
                  </td>
                  <td>
                    {item.section_label || (item.is_unplanned_section ? 'Unplanned section' : 'Planned sections')}
                    {!item.is_afe_planned ? <div className="ps-sub">Unbudgeted</div> : null}
                  </td>
                  <td className="num">{fmtMoney(item.planned_amount)}</td>
                  <td className="num">{fmtMoney(item.recorded_amount)}</td>
                  <td>{rec ? MODE_LABELS[rec.reconciliation_mode] ?? rec.reconciliation_mode : 'Recorded'}</td>
                  <td className="num"><strong>{fmtMoney(item.effective_amount)}</strong></td>
                  <td className="num">{rec ? fmtSignedMoney(item.adjustment_amount) : '—'}</td>
                  <td>
                    {rec ? (
                      <>
                        {INVOICE_STAGE_LABELS[rec.invoice_stage] ?? rec.invoice_stage}
                        {rec.invoice_number ? <div className="ps-sub">{rec.invoice_number}</div> : null}
                      </>
                    ) : '—'}
                  </td>
                  <td>{rec ? (rec.status === 'finalized' ? 'Finalized' : 'Draft') : 'Unreconciled'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      ) : (
        <p className="ps-empty">No services or non-mud consumables found in the selected scope.</p>
      )}
    </article>,
    document.body,
  )
}

export function useCostReconciliationPrint() {
  const [workspace, setWorkspace] = useState<CostReconciliationWorkspaceOut | null>(null)
  useEffect(() => {
    const clear = () => {
      setWorkspace(null)
      document.getElementById('cost-recon-print-page')?.remove()
    }
    window.addEventListener('afterprint', clear)
    return () => {
      window.removeEventListener('afterprint', clear)
      document.getElementById('cost-recon-print-page')?.remove()
    }
  }, [])
  const print = (next: CostReconciliationWorkspaceOut) => {
    document.getElementById('cost-recon-print-page')?.remove()
    const pageStyle = document.createElement('style')
    pageStyle.id = 'cost-recon-print-page'
    pageStyle.media = 'print'
    pageStyle.textContent = '@page { size: A4 landscape; margin: 8mm; }'
    document.head.appendChild(pageStyle)
    flushSync(() => setWorkspace(next))
    window.print()
  }
  return { print, printSheet: <CostReconciliationPrintSheet workspace={workspace} /> }
}
