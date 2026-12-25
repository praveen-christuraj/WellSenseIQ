import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink } from 'react-router-dom'
import {
  CalculateOutlined,
  ReceiptLongOutlined,
  SwapHorizRounded,
  WarningAmberRounded,
} from '@mui/icons-material'
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  Collapse,
  Divider,
  FormControlLabel,
  Grid,
  MenuItem,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import { FormDialog, Tag, useFormDirty } from '../Common'
import {
  ALLOCATION_LABELS,
  costReconciliationApi,
  deltaTone,
  fmtMoney,
  fmtSignedMoney,
  INVOICE_STAGE_LABELS,
  NON_MUD_CATEGORIES,
  num,
  type AllocationMethod,
  type CostGroup,
  type CostReconciliationCreatePayload,
  type CostReconciliationDateLineIn,
  type CostReconciliationItemDatesOut,
  type CostReconciliationOut,
  type CostReconciliationPreviewOut,
  type CostReconciliationReference,
  type CostReconciliationWorkspaceOut,
  type InvoiceStage,
  type ReconInvoiceOption,
  type ReconciliationMode,
  type TargetKind,
  type WorkspaceItemOut,
} from '../../lib/costReconciliation'
import { watTodayIso } from '../../lib/time'
import {
  dateDraftKey,
  DateWiseWorksheet,
  lineDraftKey,
  type DateDraftEntry,
} from './DateWiseWorksheet'

type Props = {
  open: boolean
  onClose: () => void
  onSaved: (record: CostReconciliationOut) => void
  reference: CostReconciliationReference
  workspace: CostReconciliationWorkspaceOut
  /** When null, dialog acts as "+ Add invoice-only / unrecorded item" (D2). */
  item: WorkspaceItemOut | null
  /** Optional direct record to edit (e.g. from Proforma Queue or Saved Entries tab). */
  existingRecord?: CostReconciliationOut | null
  /** Pre-switch stage to `actual_invoice` for fast Proforma -> Actual upgrade. */
  upgradeProforma?: boolean
  canFinalize: boolean
}

export function CostReconciliationDialog({
  open,
  onClose,
  onSaved,
  reference,
  workspace,
  item,
  existingRecord,
  upgradeProforma = false,
  canFinalize,
}: Props) {
  const existing = existingRecord ?? item?.reconciliation ?? null
  const isNewInvoiceOnly = !item && !existing

  // Target selection (only editable when adding a brand-new invoice-only record)
  const [afeId, setAfeId] = useState('')
  const [costGroup, setCostGroup] = useState<CostGroup>('Services')
  const [targetKind, setTargetKind] = useState<TargetKind>('service')
  const [serviceId, setServiceId] = useState('')
  const [consumableCategory, setConsumableCategory] = useState('Cement Additives')
  const [consumableId, setConsumableId] = useState('')
  const [sectionKey, setSectionKey] = useState('') // "" | "plan:<id>" | "unplan:<id>"
  const [chargeCategory, setChargeCategory] = useState('')

  // Reconciliation payload
  const [mode, setMode] = useState<ReconciliationMode>('lump_sum')
  const [confirmModeSwitch, setConfirmModeSwitch] = useState(false)
  const [allocationMethod, setAllocationMethod] = useState<AllocationMethod>('proportional')
  const [effectiveDate, setEffectiveDate] = useState(watTodayIso())
  const [inputCurrency, setInputCurrency] = useState('USD')
  const [exchangeRate, setExchangeRate] = useState('1.000')
  const [usdExchangeRate, setUsdExchangeRate] = useState('1.000')
  const [unplannedFluid, setUnplannedFluid] = useState('')
  const needsFluid = !existing && item?.item_kind === 'mud_section' && item.is_unplanned_section && item.item_code === 'Unassigned'
  const [mudShares, setMudShares] = useState<Record<string, string>>({})
  const [invoiceTotal, setInvoiceTotal] = useState('')
  const [lumpSumAmount, setLumpSumAmount] = useState('')
  const [dateDrafts, setDateDrafts] = useState<Record<string, DateDraftEntry>>({})

  // Commercial / invoice fields
  const [invoiceStage, setInvoiceStage] = useState<InvoiceStage>('actual_invoice')
  const [proformaRef, setProformaRef] = useState('')
  const [proformaAmount, setProformaAmount] = useState('')
  const [invoiceNumber, setInvoiceNumber] = useState('')
  const [invoiceDate, setInvoiceDate] = useState('')
  const [linkedInvoiceId, setLinkedInvoiceId] = useState<string | null>(null)
  const [vendorId, setVendorId] = useState<string | null>(null)
  const [remarks, setRemarks] = useState('')
  const [saveAndFinalize, setSaveAndFinalize] = useState(false)

  // Async state
  const [itemDates, setItemDates] = useState<CostReconciliationItemDatesOut | null>(null)
  const [datesLoading, setDatesLoading] = useState(false)
  const [invoices, setInvoices] = useState<ReconInvoiceOption[]>([])
  const [preview, setPreview] = useState<CostReconciliationPreviewOut | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [showAllocations, setShowAllocations] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const selectedAfe = useMemo(
    () => workspace.afes.find(a => a.id === afeId) ?? workspace.afes[0] ?? null,
    [workspace.afes, afeId],
  )
  const standardCurrency =
    existing?.standard_currency || item?.standard_currency || selectedAfe?.standard_currency || workspace.standard_currency || reference.default_currency || 'USD'

  const filteredConsumables = useMemo(
    () => reference.consumables.filter(c => c.category === consumableCategory),
    [reference.consumables, consumableCategory],
  )
  const selectedConsumable = useMemo(
    () => filteredConsumables.find(c => c.id === consumableId) ?? null,
    [filteredConsumables, consumableId],
  )

  // Hydrate form when dialog opens
  useEffect(() => {
    if (!open) return
    setError('')
    setPreview(null)
    setShowAllocations(false)
    setConfirmModeSwitch(false)
    setSaveAndFinalize(false)

    const defaultAfe = existing?.afe_id || item?.afe_id || workspace.afe_id || workspace.afes[0]?.id || ''
    const afeObj = workspace.afes.find(a => a.id === defaultAfe) ?? workspace.afes[0]
    const stdCur = existing?.standard_currency || item?.standard_currency || afeObj?.standard_currency || workspace.standard_currency || reference.default_currency || 'USD'
    const stdUsdRate = existing?.usd_exchange_rate || afeObj?.latest_usd_exchange_rate || workspace.latest_usd_exchange_rate || '1.000'

    setAfeId(defaultAfe)
    setCostGroup((existing?.cost_group || item?.cost_group || 'Services') as CostGroup)
    setTargetKind((existing?.target_kind || item?.target_kind || 'service') as TargetKind)
    setServiceId(existing?.service_id || item?.service_id || '')
    setConsumableCategory(existing?.consumable_category || item?.consumable_category || 'Cement Additives')
    setConsumableId(existing?.item_id || item?.item_id || '')
    if (existing?.unplanned_section_id || item?.unplanned_section_id) {
      setSectionKey(`unplan:${existing?.unplanned_section_id || item?.unplanned_section_id}`)
    } else if (existing?.hole_section_id || item?.hole_section_id) {
      setSectionKey(`plan:${existing?.hole_section_id || item?.hole_section_id}`)
    } else {
      setSectionKey('')
    }
    setChargeCategory(existing?.charge_category || item?.charge_category || '')

    const initMode: ReconciliationMode = existing?.reconciliation_mode || 'lump_sum'
    setUnplannedFluid('')
    setMudShares({})
    setInvoiceTotal('')
    setMode(initMode)
    setAllocationMethod(existing?.allocation_method || 'proportional')
    setEffectiveDate(
      existing?.effective_date ||
      item?.last_cost_date ||
      afeObj?.latest_cost_date ||
      watTodayIso(),
    )
    setInputCurrency(existing?.input_currency || stdCur)
    setExchangeRate(existing?.exchange_rate || '1.000')
    setUsdExchangeRate(stdUsdRate)
    setLumpSumAmount(
      existing?.lump_sum_native_amount != null
        ? String(existing.lump_sum_native_amount)
        : existing
          ? String(existing.reconciled_standard_total)
          : item
            ? String(item.recorded_amount)
            : '',
    )

    const initialDrafts: Record<string, DateDraftEntry> = {}
    if (existing?.date_lines?.length) {
      for (const dl of existing.date_lines) {
        const key = dl.source_line_id
          ? lineDraftKey(dl.cost_date, dl.source_line_id, dl.source_rate_item_id || '')
          : dateDraftKey(dl.cost_date)
        initialDrafts[key] = {
          key,
          cost_date: dl.cost_date,
          source_line_id: dl.source_line_id,
          source_rate_item_id: dl.source_rate_item_id,
          amount: String(dl.reconciled_native_amount),
          invoice_number: dl.invoice_number || '',
          remarks: dl.remarks || '',
        }
      }
    }
    setDateDrafts(initialDrafts)

    if (existing && upgradeProforma) {
      setInvoiceStage('actual_invoice')
      setProformaRef(existing.proforma_reference || existing.invoice_number || '')
      setProformaAmount(
        existing.proforma_amount != null
          ? String(existing.proforma_amount)
          : String(existing.reconciled_standard_total),
      )
      setInvoiceNumber('')
      setInvoiceDate(watTodayIso())
      setRemarks(`Actual invoice replacing proforma ${existing.proforma_reference || existing.invoice_number || existing.reconciliation_code}`)
    } else if (existing) {
      setInvoiceStage(existing.invoice_stage || 'actual_invoice')
      setProformaRef(existing.proforma_reference || '')
      setProformaAmount(existing.proforma_amount != null ? String(existing.proforma_amount) : '')
      setInvoiceNumber(existing.invoice_number || '')
      setInvoiceDate(existing.invoice_date || '')
      setRemarks(existing.remarks || '')
    } else {
      setInvoiceStage('actual_invoice')
      setProformaRef('')
      setProformaAmount('')
      setInvoiceNumber('')
      setInvoiceDate('')
      setRemarks('')
    }

    setLinkedInvoiceId(existing?.linked_invoice_id ?? null)
    setVendorId(existing?.vendor_id ?? item?.vendor_id ?? null)
  }, [open, existing, item, workspace, reference.default_currency, upgradeProforma])

  // Auto-suggest FX rate from locked AFE baseline when input currency changes
  const handleCurrencyChange = (nextCur: string) => {
    setInputCurrency(nextCur)
    if (nextCur.toUpperCase() === standardCurrency.toUpperCase()) {
      setExchangeRate('1.000')
    } else {
      const rateFromAfe = selectedAfe?.baseline_exchange_rates?.[nextCur] ?? workspace.baseline_exchange_rates?.[nextCur]
      if (rateFromAfe) setExchangeRate(String(rateFromAfe))
    }
  }

  // Load IDVS invoice options if permitted
  useEffect(() => {
    if (!open || !reference.can_link_invoices) return
    let active = true
    costReconciliationApi
      .invoices({ well_id: workspace.well_id })
      .then(rows => {
        if (active) setInvoices(rows)
      })
      .catch(() => {
        if (active) setInvoices([])
      })
    return () => {
      active = false
    }
  }, [open, reference.can_link_invoices, workspace.well_id])

  // Load recorded dates whenever target is known (needed for date-wise worksheet & live recorded snapshot)
  const targetReady = Boolean(
    afeId &&
      ((costGroup === 'Services' && serviceId) ||
        (costGroup === 'Consumables' &&
          consumableCategory &&
          (targetKind === 'consumable_category' || consumableId))),
  )

  useEffect(() => {
    if (!open || !targetReady) {
      setItemDates(null)
      return
    }
    let active = true
    setDatesLoading(true)
    const unplannedId = sectionKey.startsWith('unplan:') ? sectionKey.slice(7) : null
    const holeSecId = sectionKey.startsWith('plan:') ? sectionKey.slice(5) : null
    costReconciliationApi
      .itemDates({
        well_id: workspace.well_id,
        afe_id: afeId,
        cost_group: costGroup,
        target_kind: targetKind,
        service_id: costGroup === 'Services' ? serviceId : null,
        consumable_category: costGroup === 'Consumables' ? consumableCategory : '',
        item_kind:
          costGroup === 'Consumables' && targetKind === 'consumable_item'
            ? existing?.item_kind || item?.item_kind || selectedConsumable?.item_kind || ''
            : '',
        item_id: costGroup === 'Consumables' && targetKind === 'consumable_item' ? consumableId : null,
        unplanned_section_id: unplannedId,
        hole_section_id: holeSecId,
        charge_category: costGroup === 'Services' ? chargeCategory : '',
        include_draft: workspace.include_draft,
      })
      .then(res => {
        if (active) setItemDates(res)
      })
      .catch(() => {
        if (active) setItemDates(null)
      })
      .finally(() => {
        if (active) setDatesLoading(false)
      })
    return () => {
      active = false
    }
  }, [
    open,
    targetReady,
    workspace.well_id,
    workspace.include_draft,
    afeId,
    costGroup,
    targetKind,
    serviceId,
    consumableCategory,
    consumableId,
    sectionKey,
    chargeCategory,
    existing?.item_kind,
    item?.item_kind,
    selectedConsumable?.item_kind,
  ])

  const builtDateLines = useMemo<CostReconciliationDateLineIn[]>(() => {
    return Object.values(dateDrafts)
      .filter(d => d.amount.trim() !== '' && Number.isFinite(Number(d.amount)))
      .sort((a, b) => a.cost_date.localeCompare(b.cost_date))
      .map(d => ({
        cost_date: d.cost_date,
        source_line_id: d.source_line_id || null,
        source_rate_item_id: d.source_rate_item_id || null,
        input_currency: inputCurrency,
        exchange_rate: num(exchangeRate) || 1,
        usd_exchange_rate: num(usdExchangeRate) || 1,
        reconciled_native_amount: d.amount.trim(),
        invoice_stage: invoiceStage,
        invoice_number: d.invoice_number || invoiceNumber || '',
        invoice_date: invoiceDate || null,
        remarks: d.remarks || '',
      }))
  }, [dateDrafts, inputCurrency, exchangeRate, usdExchangeRate, invoiceStage, invoiceNumber, invoiceDate])

  const buildCreatePayload = (forFinalize: boolean): CostReconciliationCreatePayload => {
    const unplannedId = sectionKey.startsWith('unplan:') ? sectionKey.slice(7) : null
    const holeSecId = sectionKey.startsWith('plan:') ? sectionKey.slice(5) : null
    const effKind =
      costGroup === 'Services'
        ? 'service'
        : targetKind
    return {
      well_id: workspace.well_id,
      afe_id: afeId,
      cost_group: costGroup,
      target_kind: effKind,
      service_id: costGroup === 'Services' ? serviceId : null,
      consumable_category: costGroup === 'Consumables' ? consumableCategory : '',
      item_kind:
        costGroup === 'Consumables' && effKind === 'consumable_item'
          ? existing?.item_kind || item?.item_kind || selectedConsumable?.item_kind || ''
          : '',
      item_id: costGroup === 'Consumables' && effKind === 'consumable_item' ? consumableId : null,
      unplanned_section_id: unplannedId,
      hole_section_id: holeSecId,
      charge_category: costGroup === 'Services' ? chargeCategory : '',
      target_budget_key: existing?.target_budget_key || item?.target_budget_key || '',
      reconciliation_mode: mode,
      allocation_method: allocationMethod,
      effective_date: effectiveDate || null,
      input_currency: inputCurrency || standardCurrency,
      exchange_rate: num(exchangeRate) || 1,
      usd_exchange_rate: num(usdExchangeRate) || 1,
      lump_sum_native_amount: mode === 'lump_sum' ? (lumpSumAmount.trim() || '0') : null,
      date_lines: mode === 'date_wise' ? builtDateLines : [],
      invoice_stage: invoiceStage,
      proforma_reference: proformaRef.trim(),
      proforma_amount: proformaAmount.trim() ? proformaAmount.trim() : null,
      invoice_number: invoiceNumber.trim(),
      invoice_date: invoiceDate || null,
      linked_invoice_id: linkedInvoiceId,
      vendor_id: vendorId,
      remarks: remarks.trim(),
      unplanned_mud_type: needsFluid ? unplannedFluid : undefined,
      finalize: forFinalize,
    }
  }

  const runPreview = async () => {
    if (!targetReady) return
    if (mode === 'lump_sum' && lumpSumAmount.trim() === '') return
    if (mode === 'date_wise' && builtDateLines.length === 0) return
    setPreviewLoading(true)
    try {
      const payload = buildCreatePayload(false)
      const res = await costReconciliationApi.preview({
        ...payload,
        remarks: payload.remarks || 'Preview calculation',
        exclude_reconciliation_id: existing?.id ?? null,
        include_draft: workspace.include_draft,
      })
      setPreview(res)
    } catch {
      // Keep UI responsive; explicit error shows on submit
    } finally {
      setPreviewLoading(false)
    }
  }

  const switchingMode = Boolean(existing && existing.reconciliation_mode !== mode)

  const formSnapshot = useMemo(
    () => ({
      afeId,
      costGroup,
      targetKind,
      serviceId,
      consumableCategory,
      consumableId,
      sectionKey,
      mode,
      allocationMethod,
      effectiveDate,
      inputCurrency,
      exchangeRate,
      usdExchangeRate,
      lumpSumAmount, unplannedFluid, mudShares, invoiceTotal,
      dateDrafts,
      invoiceStage,
      proformaRef,
      proformaAmount,
      invoiceNumber,
      invoiceDate,
      linkedInvoiceId,
      vendorId,
      remarks,
      saveAndFinalize,
    }),
    [
      afeId, costGroup, targetKind, serviceId, consumableCategory, consumableId, sectionKey,
      mode, allocationMethod, effectiveDate, inputCurrency, exchangeRate, usdExchangeRate,
      lumpSumAmount, unplannedFluid, mudShares, invoiceTotal, dateDrafts, invoiceStage, proformaRef, proformaAmount, invoiceNumber,
      invoiceDate, linkedInvoiceId, vendorId, remarks, saveAndFinalize,
    ],
  )
  const dirty = useFormDirty(formSnapshot, open)

  const handleApplyInvoice = (inv: ReconInvoiceOption | null) => {
    setLinkedInvoiceId(inv?.id ?? null)
    if (!inv) return
    setInvoiceNumber(inv.invoice_number)
    setInvoiceDate(inv.invoice_date)
    if (inv.vendor_id) setVendorId(inv.vendor_id)
    if (inv.currency_code) handleCurrencyChange(inv.currency_code)
    const suggested = num(inv.verified_subtotal) > 0 ? inv.verified_subtotal : inv.invoice_subtotal
    if (mode === 'lump_sum' && num(suggested) >= 0) {
      setLumpSumAmount(String(suggested))
    }
  }

  const otherSections = !existing && item?.item_kind === 'mud_section' && mode === 'lump_sum'
    ? workspace.items.filter(row => row.item_kind === 'mud_section' && row.afe_id === afeId &&
        row.item_code !== 'Unassigned' && row.item_id && row.item_id !== item.item_id && !row.reconciliation && !row.mud_managed)
    : []
  const shares = otherSections.filter(row => mudShares[row.item_id!]?.trim()).map(row => ({
    item_id: row.item_id!, amount: mudShares[row.item_id!], expected_technical: row.recorded_amount,
  }))
  const allocated = shares.reduce((sum, share) => sum + num(share.amount), num(lumpSumAmount))

  const handleSubmit = async () => {
    setError('')
    if (!targetReady) {
      setError('Select an AFE and target service or consumable.')
      return
    }
    if (mode === 'lump_sum' && (lumpSumAmount.trim() === '' || num(lumpSumAmount) < 0)) {
      setError('Enter a valid non-negative lump-sum reconciled amount (use 0.000 to zero out).')
      return
    }
    if (mode === 'date_wise' && builtDateLines.length === 0) {
      setError('Enter a reconciled amount on at least one date before saving in date-wise mode.')
      return
    }
    if (switchingMode && !confirmModeSwitch) {
      setError('Confirm switching reconciliation mode before saving.')
      return
    }
    if (!remarks.trim()) {
      setError('Remarks / commercial justification is required.')
      return
    }

    setBusy(true)
    try {
      const doFinalize = Boolean(saveAndFinalize && canFinalize)
      let saved: CostReconciliationOut
      if (existing) {
        saved = await costReconciliationApi.update(existing.id, {
          expected_revision: existing.revision,
          confirm_mode_switch: switchingMode ? confirmModeSwitch : false,
          reconciliation_mode: mode,
          allocation_method: allocationMethod,
          effective_date: effectiveDate || null,
          input_currency: inputCurrency || standardCurrency,
          exchange_rate: num(exchangeRate) || 1,
          usd_exchange_rate: num(usdExchangeRate) || 1,
          lump_sum_native_amount: mode === 'lump_sum' ? lumpSumAmount.trim() : null,
          date_lines: mode === 'date_wise' ? builtDateLines : [],
          invoice_stage: invoiceStage,
          proforma_reference: proformaRef.trim(),
          proforma_amount: proformaAmount.trim() ? proformaAmount.trim() : null,
          invoice_number: invoiceNumber.trim(),
          invoice_date: invoiceDate || null,
          linked_invoice_id: linkedInvoiceId,
          vendor_id: vendorId,
          remarks: remarks.trim(),
          finalize: doFinalize,
        })
      } else {
        const payload = buildCreatePayload(doFinalize)
        if (item?.item_kind === 'mud_section') payload.expected_technical = item.recorded_amount
        if (shares.length) {
          if (!invoiceNumber.trim() || !invoiceTotal.trim() || Math.abs(allocated - num(invoiceTotal)) >= 0.0005) {
            setError('Enter the invoice number and allocate its exact total across sections.')
            return
          }
          payload.additional_mud_sections = shares
          payload.mud_invoice_total = invoiceTotal
        }
        saved = await costReconciliationApi.create(payload)
      }
      onSaved(saved)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save cost reconciliation.')
    } finally {
      setBusy(false)
    }
  }

  const liveRecorded = itemDates
    ? num(itemDates.recorded_total)
    : existing
      ? num(existing.live_recorded_standard)
      : item
        ? num(item.recorded_amount)
        : 0
  const fx = num(exchangeRate) > 0 ? num(exchangeRate) : 1
  const computedReconciled = useMemo(() => {
    if (mode === 'lump_sum') return lumpSumAmount.trim() === '' ? liveRecorded : num(lumpSumAmount) * fx
    if (!itemDates) {
      return builtDateLines.reduce((acc, dl) => acc + num(dl.reconciled_native_amount) * fx, 0)
    }
    let total = 0
    const known = new Set(itemDates.dates.map(d => d.cost_date))
    for (const grp of itemDates.dates) {
      const de = dateDrafts[dateDraftKey(grp.cost_date)]
      const lineEdits = grp.lines.filter(ln => Boolean(dateDrafts[lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)]?.amount.trim()))
      if (de && de.amount.trim() !== '') {
        total += num(de.amount) * fx
      } else if (lineEdits.length > 0) {
        total += grp.lines.reduce((a, ln) => {
          const le = dateDrafts[lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)]
          return a + (le && le.amount.trim() !== '' ? num(le.amount) * fx : num(ln.standard_amount))
        }, 0)
      } else {
        total += num(grp.recorded_day_total)
      }
    }
    for (const d of Object.values(dateDrafts)) {
      if (!d.source_line_id && !known.has(d.cost_date) && d.amount.trim() !== '') {
        total += num(d.amount) * fx
      }
    }
    return total
  }, [mode, lumpSumAmount, fx, liveRecorded, itemDates, builtDateLines, dateDrafts])

  const liveDelta = computedReconciled - liveRecorded
  const isFinalizedLocked = Boolean(existing && existing.status === 'finalized')
  const titleText = isNewInvoiceOnly
    ? 'Add invoice-only reconciliation item'
    : upgradeProforma
      ? `Upgrade proforma to actual invoice — ${existing?.item_name || item?.item_name}`
      : existing
        ? `Edit reconciliation (${existing.reconciliation_code})`
        : `Reconcile ${item?.item_name || 'item'}`

  const subtitleText = isNewInvoiceOnly
    ? 'Record a late vendor invoice or credit note for a service or non-mud consumable with zero recorded daily lines. Submitted daily reports are never modified.'
    : `${workspace.well_code} · ${existing?.afe_code || item?.afe_code} · ${existing?.cost_group || item?.cost_group}${(existing?.section_label || item?.section_label) ? ` · ${existing?.section_label || item?.section_label}` : ''}. Non-destructive overlay — submitted daily cost sheets stay intact.`

  return (
    <FormDialog
      open={open}
      title={titleText}
      subtitle={subtitleText}
      onClose={onClose}
      onSubmit={handleSubmit}
      busy={busy}
      busyLabel={saveAndFinalize ? 'Saving & finalizing...' : 'Saving...'}
      submitLabel={saveAndFinalize && canFinalize ? 'Save & finalize' : existing ? 'Update draft' : 'Save draft'}
      submitDisabled={isFinalizedLocked || workspace.is_frozen}
      maxWidth="lg"
      dirty={dirty}
    >
      <Box display="flex" flexDirection="column" gap={2.25}>
        {error && <Alert severity="error">{error}</Alert>}

        {isFinalizedLocked && (
          <Alert severity="info">
            This reconciliation is <strong>finalized</strong> (rev {existing?.revision}). Reopen it from the table with a reason before making edits or upgrading from proforma.
          </Alert>
        )}

        {existing?.recorded_changed && (
          <Alert severity="warning" icon={<WarningAmberRounded />}>
            Recorded daily cost changed by <strong>{fmtSignedMoney(existing.recorded_drift, standardCurrency)}</strong> since this record was saved (snapshot {fmtMoney(existing.recorded_standard_snapshot, standardCurrency)} → live {fmtMoney(existing.live_recorded_standard, standardCurrency)}). Review and save to refresh the snapshot.
          </Alert>
        )}

        {/* Header summary strip for existing / workspace targets */}
        {!isNewInvoiceOnly && (
          <Paper
            variant="outlined"
            sx={{ p: 1.75, borderRadius: 2, display: 'flex', flexWrap: 'wrap', gap: 2.5, alignItems: 'center', justifyContent: 'space-between', bgcolor: 'background.default' }}
          >
            <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
              <Typography fontWeight={800} fontSize={14.5}>
                {existing?.item_code || item?.item_code ? `${existing?.item_code || item?.item_code} — ` : ''}
                {existing?.item_name || item?.item_name}
              </Typography>
              {(existing?.is_unplanned_section || item?.is_unplanned_section) && (
                <Tag tone="warning">Unplanned section</Tag>
              )}
              {!(existing?.is_afe_planned ?? item?.is_afe_planned ?? true) && (
                <Tag tone="info">Unbudgeted</Tag>
              )}
              {(existing?.is_invoice_only || item?.is_invoice_only) && (
                <Tag tone="neutral">Invoice-only</Tag>
              )}
            </Box>
            <Box display="flex" gap={3} flexWrap="wrap">
              <Box>
                <Typography fontSize={10.5} fontWeight={700} color="text.secondary">{(existing?.item_kind ?? item?.item_kind) === 'mud_section' ? 'TECHNICAL MUD COST' : 'RECORDED DAILY'}</Typography>
                <Typography fontSize={14} fontWeight={700} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
                  {fmtMoney(liveRecorded, standardCurrency)}
                </Typography>
              </Box>
              <Box>
                <Typography fontSize={10.5} fontWeight={700} color="text.secondary">NEW RECONCILED</Typography>
                <Typography fontSize={14} fontWeight={800} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
                  {fmtMoney(computedReconciled, standardCurrency)}
                </Typography>
              </Box>
              <Box>
                <Typography fontSize={10.5} fontWeight={700} color="text.secondary">ADJUSTMENT (Δ)</Typography>
                <Typography
                  fontSize={14}
                  fontWeight={800}
                  sx={{ fontFamily: 'var(--wcp-font-mono)', color: `var(--wcp-tone-${deltaTone(liveDelta)}-fg)` }}
                >
                  {fmtSignedMoney(liveDelta, standardCurrency)}
                </Typography>
              </Box>
            </Box>
          </Paper>
        )}

        {/* Target picker (only for + Add invoice-only item) */}
        {isNewInvoiceOnly && (
          <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
            <Typography fontSize={12} fontWeight={800} letterSpacing=".06em" color="text.secondary" sx={{ mb: 1.5 }}>
              1. TARGET SERVICE OR NON-MUD CONSUMABLE
            </Typography>
            <Grid container spacing={1.5}>
              <Grid size={{ xs: 12, sm: 4 }}>
                <TextField
                  select
                  fullWidth
                  size="small"
                  label="AFE"
                  value={afeId}
                  onChange={e => setAfeId(e.target.value)}
                >
                  {workspace.afes.map(a => (
                    <MenuItem key={a.id} value={a.id}>
                      {a.afe_code} — {a.afe_name} ({a.standard_currency})
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid size={{ xs: 12, sm: 4 }}>
                <TextField
                  select
                  fullWidth
                  size="small"
                  label="Cost group"
                  value={costGroup}
                  onChange={e => {
                    const next = e.target.value as CostGroup
                    setCostGroup(next)
                    setTargetKind(next === 'Services' ? 'service' : 'consumable_item')
                  }}
                >
                  <MenuItem value="Services">Services</MenuItem>
                  <MenuItem value="Consumables">Consumables (non-mud)</MenuItem>
                </TextField>
              </Grid>
              <Grid size={{ xs: 12, sm: 4 }}>
                <TextField
                  select
                  fullWidth
                  size="small"
                  label="Hole section scope (optional)"
                  value={sectionKey}
                  onChange={e => setSectionKey(e.target.value)}
                >
                  <MenuItem value="">Whole AFE (planned sections)</MenuItem>
                  {workspace.sections.map(sec => (
                    <MenuItem key={`${sec.is_unplanned ? 'unplan' : 'plan'}:${sec.id}`} value={`${sec.is_unplanned ? 'unplan' : 'plan'}:${sec.id}`}>
                      {sec.code} — {sec.name}{sec.is_unplanned ? ' (Unplanned section)' : ''}
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>

              {costGroup === 'Services' ? (
                <Grid size={{ xs: 12, sm: 8 }}>
                  <Autocomplete
                    size="small"
                    options={reference.services}
                    value={reference.services.find(s => s.id === serviceId) ?? null}
                    onChange={(_e, val) => setServiceId(val?.id ?? '')}
                    getOptionLabel={o => `${o.service_code} — ${o.service_name}`}
                    renderInput={params => <TextField {...params} label="Service" required />}
                  />
                </Grid>
              ) : (
                <>
                  <Grid size={{ xs: 12, sm: 4 }}>
                    <TextField
                      select
                      fullWidth
                      size="small"
                      label="Category (Mud excluded)"
                      value={consumableCategory}
                      onChange={e => {
                        setConsumableCategory(e.target.value)
                        setConsumableId('')
                      }}
                    >
                      {NON_MUD_CATEGORIES.map(cat => (
                        <MenuItem key={cat} value={cat}>{cat}</MenuItem>
                      ))}
                    </TextField>
                  </Grid>
                  <Grid size={{ xs: 12, sm: 4 }}>
                    <TextField
                      select
                      fullWidth
                      size="small"
                      label="Reconciliation level"
                      value={targetKind}
                      onChange={e => setTargetKind(e.target.value as TargetKind)}
                    >
                      <MenuItem value="consumable_item">Specific item</MenuItem>
                      <MenuItem value="consumable_category">Whole category bucket</MenuItem>
                    </TextField>
                  </Grid>
                  {targetKind === 'consumable_item' && (
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <Autocomplete
                        size="small"
                        options={filteredConsumables}
                        value={selectedConsumable}
                        onChange={(_e, val) => setConsumableId(val?.id ?? '')}
                        getOptionLabel={o => `${o.item_code} — ${o.item_name}`}
                        renderInput={params => <TextField {...params} label="Consumable item" required />}
                      />
                    </Grid>
                  )}
                </>
              )}
            </Grid>
            {costGroup === 'Consumables' && (
              <Typography fontSize={11.5} color="text.secondary" sx={{ mt: 1 }}>
                For mud, select a submitted section in the workspace. Technical calculations are available in{' '}
                <RouterLink to="/daily-cost/mud-cost-analysis">Mud Cost Analysis</RouterLink>.
              </Typography>
            )}
          </Paper>
        )}

        {/* Mode toggle + currency/FX row */}
        <Box display="flex" flexWrap="wrap" alignItems="center" justifyContent="space-between" gap={2}>
          <Box>
            <Typography fontSize={11.5} fontWeight={800} letterSpacing=".06em" color="text.secondary" sx={{ mb: 0.5 }}>
              RECONCILIATION MODE
            </Typography>
            <ToggleButtonGroup
              size="small"
              exclusive
              disabled={isFinalizedLocked}
              value={mode}
              onChange={(_e, val) => {
                if (val) setMode(val)
              }}
            >
              <ToggleButton value="lump_sum" sx={{ px: 2, fontWeight: 700 }}>
                Lump-sum (whole well / AFE)
              </ToggleButton>
              <ToggleButton value="date_wise" sx={{ px: 2, fontWeight: 700 }}>
                Date-wise (specific dates)
              </ToggleButton>
            </ToggleButtonGroup>
          </Box>

          <Box display="flex" gap={1.25} flexWrap="wrap" alignItems="center">
            <TextField
              select
              size="small"
              label="Invoice currency"
              disabled={isFinalizedLocked}
              value={inputCurrency}
              onChange={e => handleCurrencyChange(e.target.value)}
              sx={{ width: 135 }}
            >
              {reference.currencies.map(c => (
                <MenuItem key={c.code} value={c.code}>{c.code}</MenuItem>
              ))}
            </TextField>
            {inputCurrency.toUpperCase() !== standardCurrency.toUpperCase() && (
              <TextField
                size="small"
                type="number"
                label={`FX → ${standardCurrency}`}
                disabled={isFinalizedLocked}
                value={exchangeRate}
                onChange={e => setExchangeRate(e.target.value)}
                inputProps={{ step: '0.001', min: '0.0001' }}
                sx={{ width: 135 }}
              />
            )}
            {standardCurrency.toUpperCase() !== 'USD' && (
              <TextField
                size="small"
                type="number"
                label={`${standardCurrency} → USD`}
                disabled={isFinalizedLocked}
                value={usdExchangeRate}
                onChange={e => setUsdExchangeRate(e.target.value)}
                inputProps={{ step: '0.001', min: '0.0001' }}
                sx={{ width: 135 }}
              />
            )}
          </Box>
        </Box>

        {switchingMode && (
          <Alert severity="warning" icon={<SwapHorizRounded />}>
            <Box display="flex" flexDirection="column" gap={0.5}>
              <Typography fontSize={12.5}>
                You are switching this reconciliation from <strong>{existing?.reconciliation_mode === 'lump_sum' ? 'Lump-sum' : 'Date-wise'}</strong> to <strong>{mode === 'lump_sum' ? 'Lump-sum' : 'Date-wise'}</strong>. Prior {existing?.reconciliation_mode === 'date_wise' ? 'date override lines will be cleared' : 'lump-sum override will be replaced'} when saved (previous values stay preserved in Revision History).
              </Typography>
              <FormControlLabel
                control={<Checkbox size="small" checked={confirmModeSwitch} onChange={e => setConfirmModeSwitch(e.target.checked)} />}
                label={<Typography fontSize={12} fontWeight={700}>Confirm mode switch</Typography>}
              />
            </Box>
          </Alert>
        )}

        {needsFluid && <TextField select required label="Unplanned section mud type" value={unplannedFluid}
          onChange={e => setUnplannedFluid(e.target.value)}>
          {['WBM', 'OBM', 'SOBM', 'OTHERS', ...(item.scope === 'completion' ? ['BRINE'] : [])].map(fluid =>
            <MenuItem key={fluid} value={fluid}>{fluid === 'BRINE' ? 'Brine' : fluid}</MenuItem>)}
        </TextField>}
        {otherSections.length > 0 && <details>
          <summary>Split one invoice across mud sections on this AFE</summary>
          <Typography variant="body2" sx={{ my: 1 }}>
            Enter this section’s share below as the final reconciled total. Leave unused sections blank.
            Each included section is saved separately under the same invoice number.
          </Typography>
          <Box display="flex" flexWrap="wrap" gap={2}>
            <TextField label={`Invoice total (${inputCurrency})`} type="number" size="small"
              value={invoiceTotal} onChange={e => setInvoiceTotal(e.target.value)}
              helperText={`Allocated ${fmtMoney(allocated, inputCurrency)}`}/>
            {otherSections.map(row => <TextField key={row.item_id} label={row.item_name} type="number"
              size="small" value={mudShares[row.item_id!] ?? ''}
              inputProps={{ min: 0, step: '0.001' }}
              helperText={`Technical ${fmtMoney(row.recorded_amount, standardCurrency)}`}
              onChange={e => setMudShares({ ...mudShares, [row.item_id!]: e.target.value })}/>)}
          </Box>
        </details>}
        {/* Mode-specific editor */}
        {mode === 'lump_sum' ? (
          <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
            <Grid container spacing={2} alignItems="center">
              <Grid size={{ xs: 12, sm: 4 }}>
                <TextField
                  fullWidth
                  size="small"
                  type="number"
                  required
                  disabled={isFinalizedLocked}
                  label={`Final reconciled total (${inputCurrency})`}
                  value={lumpSumAmount}
                  onChange={e => setLumpSumAmount(e.target.value)}
                  helperText={
                    inputCurrency !== standardCurrency
                      ? `= ${fmtMoney(num(lumpSumAmount) * fx, standardCurrency)}`
                      : `e.g. $50,000 → $50,155 (+155) or credit note $49,200 (−800)`
                  }
                  inputProps={{ step: '0.001', min: '0', style: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 700 } }}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 4 }}>
                <TextField
                  fullWidth
                  size="small"
                  type="date"
                  disabled={isFinalizedLocked}
                  label="Effective anchor date"
                  value={effectiveDate}
                  onChange={e => setEffectiveDate(e.target.value)}
                  InputLabelProps={{ shrink: true }}
                  helperText="Default: latest recorded cost date (excluded from spike alerts)"
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 4 }}>
                <TextField
                  select
                  fullWidth
                  size="small"
                  disabled={isFinalizedLocked}
                  label="Downstream split method"
                  value={allocationMethod}
                  onChange={e => setAllocationMethod(e.target.value as AllocationMethod)}
                  helperText="How Δ allocates across sections/activities/classifications"
                >
                  {Object.entries(ALLOCATION_LABELS).map(([val, label]) => (
                    <MenuItem key={val} value={val}>{label}</MenuItem>
                  ))}
                </TextField>
              </Grid>
            </Grid>
          </Paper>
        ) : datesLoading ? (
          <Box display="flex" alignItems="center" gap={1.5} py={3} justifyContent="center">
            <CircularProgress size={20} />
            <Typography fontSize={13} color="text.secondary">Loading recorded daily cost dates...</Typography>
          </Box>
        ) : (
          <DateWiseWorksheet
            dates={itemDates?.dates ?? []}
            drafts={dateDrafts}
            onChange={setDateDrafts}
            inputCurrency={inputCurrency}
            standardCurrency={standardCurrency}
            exchangeRate={fx}
            disabled={isFinalizedLocked}
          />
        )}

        <Divider />

        {/* Commercial / Invoice & Proforma-to-Actual metadata */}
        <Box>
          <Box display="flex" alignItems="center" justifyContent="space-between" mb={1.25} flexWrap="wrap" gap={1}>
            <Typography fontSize={11.5} fontWeight={800} letterSpacing=".06em" color="text.secondary">
              COMMERCIAL &amp; INVOICE REFERENCE
            </Typography>
            {reference.can_link_invoices && (
              <Autocomplete
                size="small"
                disabled={isFinalizedLocked}
                options={invoices}
                value={invoices.find(i => i.id === linkedInvoiceId) ?? null}
                onChange={(_e, val) => handleApplyInvoice(val)}
                getOptionLabel={o => `${o.invoice_number} · ${o.vendor_name} (${o.currency_code} ${fmtMoney(o.verified_subtotal || o.invoice_subtotal)})`}
                sx={{ width: { xs: '100%', sm: 380 } }}
                renderInput={params => (
                  <TextField
                    {...params}
                    label="Link verified IDVS invoice (optional)"
                    InputProps={{
                      ...params.InputProps,
                      startAdornment: (
                        <>
                          <ReceiptLongOutlined fontSize="small" sx={{ mr: 0.75, color: 'text.secondary' }} />
                          {params.InputProps.startAdornment}
                        </>
                      ),
                    }}
                  />
                )}
              />
            )}
          </Box>
          <Grid container spacing={1.5}>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                select
                fullWidth
                size="small"
                disabled={isFinalizedLocked}
                label="Invoice stage"
                value={invoiceStage}
                onChange={e => setInvoiceStage(e.target.value as InvoiceStage)}
              >
                {Object.entries(INVOICE_STAGE_LABELS).map(([val, label]) => (
                  <MenuItem key={val} value={val}>{label}</MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                fullWidth
                size="small"
                disabled={isFinalizedLocked}
                label="Invoice number"
                value={invoiceNumber}
                onChange={e => setInvoiceNumber(e.target.value)}
                placeholder="e.g. INV-2026-0881"
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                fullWidth
                size="small"
                type="date"
                disabled={isFinalizedLocked}
                label="Invoice date"
                value={invoiceDate}
                onChange={e => setInvoiceDate(e.target.value)}
                InputLabelProps={{ shrink: true }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <Autocomplete
                size="small"
                disabled={isFinalizedLocked}
                options={reference.vendors}
                value={reference.vendors.find(v => v.id === vendorId) ?? null}
                onChange={(_e, val) => setVendorId(val?.id ?? null)}
                getOptionLabel={o => `${o.vendor_code} — ${o.vendor_name}`}
                renderInput={params => <TextField {...params} label="Vendor (optional)" />}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                fullWidth
                size="small"
                disabled={isFinalizedLocked}
                label="Proforma reference (if upgrading)"
                value={proformaRef}
                onChange={e => setProformaRef(e.target.value)}
                placeholder="e.g. PF-2026-014"
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                fullWidth
                size="small"
                type="number"
                disabled={isFinalizedLocked}
                label={`Prior proforma (${standardCurrency})`}
                value={proformaAmount}
                onChange={e => setProformaAmount(e.target.value)}
                inputProps={{ step: '0.001', min: '0', style: { fontFamily: 'var(--wcp-font-mono)' } }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 5 }}>
              <TextField
                fullWidth
                size="small"
                required
                disabled={isFinalizedLocked}
                label="Remarks / justification"
                value={remarks}
                onChange={e => setRemarks(e.target.value)}
                placeholder="Reason for invoice variance, credit note, or date-wise correction"
              />
            </Grid>
          </Grid>
        </Box>

        {/* Live server preview + Save & finalize option */}
        <Box display="flex" flexWrap="wrap" alignItems="center" justifyContent="space-between" gap={1.5}>
          <Box display="flex" alignItems="center" gap={1}>
            <Button
              size="small"
              variant="outlined"
              startIcon={previewLoading ? <CircularProgress size={14} /> : <CalculateOutlined />}
              onClick={runPreview}
              disabled={!targetReady || previewLoading || shares.length > 0}
            >
              Preview allocation
            </Button>
            {preview && (
              <Button size="small" color="inherit" onClick={() => setShowAllocations(s => !s)}>
                {showAllocations ? 'Hide' : 'Show'} {preview.allocations.length} allocation row(s)
              </Button>
            )}
          </Box>
          {canFinalize && !isFinalizedLocked && (
            <FormControlLabel
              control={
                <Checkbox
                  size="small"
                  checked={saveAndFinalize}
                  onChange={e => setSaveAndFinalize(e.target.checked)}
                />
              }
              label={
                <Typography fontSize={12.5} fontWeight={700}>
                  Save &amp; finalize immediately
                </Typography>
              }
            />
          )}
        </Box>

        {preview && !preview.valid && preview.conflict_error && (
          <Alert severity="error">{preview.conflict_error}</Alert>
        )}
        {preview && preview.warnings.length > 0 && (
          <Alert severity="info">{preview.warnings.join(' · ')}</Alert>
        )}
        <Collapse in={Boolean(preview && showAllocations && preview.allocations.length > 0)}>
          {preview && (
            <Paper variant="outlined" sx={{ maxHeight: 200, overflow: 'auto', borderRadius: 1.5 }}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Date</TableCell>
                    <TableCell>Section / Phase / Activity</TableCell>
                    <TableCell>Class</TableCell>
                    <TableCell align="right">Δ ({preview.standard_currency})</TableCell>
                    <TableCell align="right">Δ (USD)</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {preview.allocations.map((al, idx) => (
                    <TableRow key={`${al.cost_date}-${idx}`}>
                      <TableCell sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 11.5 }}>{al.cost_date}</TableCell>
                      <TableCell sx={{ fontSize: 11.5 }}>
                        {[al.section_label, al.phase_label, al.activity_label].filter(Boolean).join(' · ') || al.budget_key}
                      </TableCell>
                      <TableCell sx={{ fontSize: 11.5 }}>{al.classification}</TableCell>
                      <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 11.5 }}>
                        {fmtSignedMoney(al.delta_standard)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 11.5 }}>
                        {fmtSignedMoney(al.delta_usd)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Paper>
          )}
        </Collapse>
      </Box>
    </FormDialog>
  )
}
