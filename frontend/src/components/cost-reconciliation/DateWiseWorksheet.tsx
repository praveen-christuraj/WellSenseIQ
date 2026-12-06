import { Fragment, useMemo, useState } from 'react'
import {
  AddRounded,
  ClearRounded,
  ExpandLessRounded,
  ExpandMoreRounded,
  RestartAltRounded,
} from '@mui/icons-material'
import {
  Box,
  Button,
  Chip,
  IconButton,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import {
  deltaTone,
  fmtMoney,
  fmtSignedMoney,
  num,
  type ItemDateGroupOut,
} from '../../lib/costReconciliation'
import { watTodayIso } from '../../lib/time'

export type DateDraftEntry = {
  /** Exact key: `date:<YYYY-MM-DD>` for date-total override, or `line:<YYYY-MM-DD>:<source_line_key>` */
  key: string
  cost_date: string
  source_line_id: string | null
  source_rate_item_id: string | null
  amount: string
  invoice_number: string
  remarks: string
  isExtraDate?: boolean
}

export function dateDraftKey(costDate: string): string {
  return `date:${costDate}`
}

export function lineDraftKey(costDate: string, lineId: string, rateItemId = ''): string {
  return `line:${costDate}:${lineId}:${rateItemId}`
}

type Props = {
  dates: ItemDateGroupOut[]
  drafts: Record<string, DateDraftEntry>
  onChange: (next: Record<string, DateDraftEntry>) => void
  inputCurrency: string
  standardCurrency: string
  exchangeRate: number
  disabled?: boolean
}

export function DateWiseWorksheet({
  dates,
  drafts,
  onChange,
  inputCurrency,
  standardCurrency,
  exchangeRate,
  disabled = false,
}: Props) {
  const [expandedDates, setExpandedDates] = useState<Record<string, boolean>>({})
  const [extraDateInput, setExtraDateInput] = useState<string>(watTodayIso())
  const [onlyOverridden, setOnlyOverridden] = useState(false)

  const fx = exchangeRate > 0 ? exchangeRate : 1
  const sameCurrency = inputCurrency.toUpperCase() === standardCurrency.toUpperCase()

  const knownDateSet = useMemo(() => new Set(dates.map(d => d.cost_date)), [dates])

  const extraDrafts = useMemo(
    () =>
      Object.values(drafts)
        .filter(item => item.source_line_id === null && !knownDateSet.has(item.cost_date))
        .sort((a, b) => a.cost_date.localeCompare(b.cost_date)),
    [drafts, knownDateSet],
  )

  const toggleExpand = (costDate: string) => {
    setExpandedDates(prev => ({ ...prev, [costDate]: !prev[costDate] }))
  }

  const setDateOverride = (costDate: string, amount: string, extra?: Partial<DateDraftEntry>) => {
    const next = { ...drafts }
    // Clear any line-level overrides on the same date so modes never collide on one date.
    for (const key of Object.keys(next)) {
      if (key.startsWith(`line:${costDate}:`)) delete next[key]
    }
    const k = dateDraftKey(costDate)
    if (amount === '' && !extra?.invoice_number && !extra?.remarks && !next[k]?.isExtraDate) {
      delete next[k]
    } else {
      const prev = next[k]
      next[k] = {
        key: k,
        cost_date: costDate,
        source_line_id: null,
        source_rate_item_id: null,
        amount,
        invoice_number: extra?.invoice_number ?? prev?.invoice_number ?? '',
        remarks: extra?.remarks ?? prev?.remarks ?? '',
        isExtraDate: extra?.isExtraDate ?? prev?.isExtraDate ?? false,
      }
    }
    onChange(next)
  }

  const setLineOverride = (
    costDate: string,
    lineId: string,
    rateItemId: string,
    amount: string,
    extra?: Partial<DateDraftEntry>,
  ) => {
    const next = { ...drafts }
    delete next[dateDraftKey(costDate)]
    const k = lineDraftKey(costDate, lineId, rateItemId)
    if (amount === '' && !extra?.invoice_number && !extra?.remarks) {
      delete next[k]
    } else {
      const prev = next[k]
      next[k] = {
        key: k,
        cost_date: costDate,
        source_line_id: lineId,
        source_rate_item_id: rateItemId || null,
        amount,
        invoice_number: extra?.invoice_number ?? prev?.invoice_number ?? '',
        remarks: extra?.remarks ?? prev?.remarks ?? '',
      }
    }
    onChange(next)
  }

  const clearDate = (costDate: string) => {
    const next = { ...drafts }
    delete next[dateDraftKey(costDate)]
    for (const key of Object.keys(next)) {
      if (key.startsWith(`line:${costDate}:`)) delete next[key]
    }
    onChange(next)
  }

  const addExtraDate = () => {
    if (!extraDateInput) return
    if (knownDateSet.has(extraDateInput)) {
      // Focus existing row by setting empty placeholder if not already overridden
      const k = dateDraftKey(extraDateInput)
      if (!drafts[k]) {
        const existing = dates.find(d => d.cost_date === extraDateInput)
        const prefill = existing ? (num(existing.recorded_day_total) / fx).toFixed(3) : '0.000'
        setDateOverride(extraDateInput, prefill)
      }
      return
    }
    setDateOverride(extraDateInput, '0.000', { isExtraDate: true })
  }

  const clearAll = () => onChange({})

  const summary = useMemo(() => {
    let unchangedSum = 0
    let recordedSum = 0
    let overriddenSum = 0
    let overriddenDatesCount = 0
    let overriddenLinesCount = 0

    for (const grp of dates) {
      const recDay = num(grp.recorded_day_total)
      recordedSum += recDay
      const dEntry = drafts[dateDraftKey(grp.cost_date)]
      const lineEntries = grp.lines
        .map(ln => ({ ln, entry: drafts[lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)] }))
        .filter(item => item.entry && item.entry.amount.trim() !== '')

      if (dEntry && dEntry.amount.trim() !== '') {
        overriddenDatesCount += 1
        overriddenLinesCount += 1
        overriddenSum += num(dEntry.amount) * fx
      } else if (lineEntries.length > 0) {
        overriddenDatesCount += 1
        overriddenLinesCount += lineEntries.length
        for (const ln of grp.lines) {
          const le = drafts[lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)]
          if (le && le.amount.trim() !== '') {
            overriddenSum += num(le.amount) * fx
          } else {
            unchangedSum += num(ln.standard_amount)
          }
        }
      } else {
        unchangedSum += recDay
      }
    }

    for (const ex of extraDrafts) {
      if (ex.amount.trim() !== '') {
        overriddenDatesCount += 1
        overriddenLinesCount += 1
        overriddenSum += num(ex.amount) * fx
      }
    }

    const totalReconciled = unchangedSum + overriddenSum
    const delta = totalReconciled - recordedSum
    return {
      unchangedSum,
      recordedSum,
      overriddenSum,
      totalReconciled,
      delta,
      overriddenDatesCount,
      overriddenLinesCount,
    }
  }, [dates, drafts, extraDrafts, fx])

  const visibleDates = useMemo(() => {
    if (!onlyOverridden) return dates
    return dates.filter(grp => {
      const hasDate = Boolean(drafts[dateDraftKey(grp.cost_date)]?.amount.trim())
      const hasLine = grp.lines.some(ln => Boolean(drafts[lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)]?.amount.trim()))
      return hasDate || hasLine
    })
  }, [dates, drafts, onlyOverridden])

  const tone = deltaTone(summary.delta)

  return (
    <Box>
      <Box
        display="flex"
        flexWrap="wrap"
        alignItems="center"
        justifyContent="space-between"
        gap={1.25}
        sx={{ mb: 1.5 }}
      >
        <Typography fontSize={12.5} color="text.secondary">
          Leave a date blank to <strong>keep its recorded daily cost</strong> unchanged. Enter a reconciled amount only on the date(s) — or expanded daily lines — that changed.
        </Typography>
        <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
          <Chip
            size="small"
            clickable
            label={onlyOverridden ? `Overridden only (${summary.overriddenDatesCount})` : 'Show overridden only'}
            color={onlyOverridden ? 'primary' : 'default'}
            variant={onlyOverridden ? 'filled' : 'outlined'}
            onClick={() => setOnlyOverridden(v => !v)}
          />
          {!disabled && (
            <>
              <TextField
                size="small"
                type="date"
                value={extraDateInput}
                onChange={e => setExtraDateInput(e.target.value)}
                sx={{ width: 152 }}
                inputProps={{ 'aria-label': 'Extra invoice date' }}
              />
              <Button size="small" variant="outlined" startIcon={<AddRounded />} onClick={addExtraDate}>
                Add invoice date
              </Button>
              {summary.overriddenLinesCount > 0 && (
                <Tooltip title="Clear all date overrides">
                  <Button size="small" color="inherit" startIcon={<RestartAltRounded />} onClick={clearAll}>
                    Clear
                  </Button>
                </Tooltip>
              )}
            </>
          )}
        </Box>
      </Box>

      <TableContainer
        component={Paper}
        variant="outlined"
        sx={{ maxHeight: 360, overflow: 'auto', borderRadius: 2 }}
      >
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell sx={{ width: 34, px: 0.75 }} />
              <TableCell sx={{ fontWeight: 700, fontSize: 11.5 }}>DATE</TableCell>
              <TableCell sx={{ fontWeight: 700, fontSize: 11.5 }}>DAILY SHEET / SECTION</TableCell>
              <TableCell align="right" sx={{ fontWeight: 700, fontSize: 11.5 }}>
                RECORDED ({standardCurrency})
              </TableCell>
              <TableCell align="right" sx={{ fontWeight: 700, fontSize: 11.5, minWidth: 165 }}>
                RECONCILED ({inputCurrency})
              </TableCell>
              <TableCell align="right" sx={{ fontWeight: 700, fontSize: 11.5 }}>
                ADJUSTMENT ({standardCurrency})
              </TableCell>
              <TableCell sx={{ fontWeight: 700, fontSize: 11.5, minWidth: 140 }}>INVOICE / NOTE</TableCell>
              <TableCell sx={{ width: 36, px: 0.5 }} />
            </TableRow>
          </TableHead>
          <TableBody>
            {visibleDates.length === 0 && extraDrafts.length === 0 && (
              <TableRow>
                <TableCell colSpan={8} sx={{ py: 3, textAlign: 'center', color: 'text.secondary', fontSize: 13.5 }}>
                  {dates.length === 0
                    ? 'No recorded daily cost lines yet for this item. Use “Add invoice date” above to post date-wise invoice charges.'
                    : 'No overridden dates match the filter. Toggle “Show overridden only” off to view all recorded dates.'}
                </TableCell>
              </TableRow>
            )}

            {visibleDates.map(grp => {
              const dKey = dateDraftKey(grp.cost_date)
              const dEntry = drafts[dKey]
              const lineOverrides = grp.lines.filter(ln =>
                Boolean(drafts[lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)]?.amount.trim()),
              )
              const hasDateOverride = Boolean(dEntry && dEntry.amount.trim() !== '')
              const hasLineOverrides = lineOverrides.length > 0
              const expanded = Boolean(expandedDates[grp.cost_date]) || hasLineOverrides
              const recDay = num(grp.recorded_day_total)

              let effectiveStd = recDay
              if (hasDateOverride) {
                effectiveStd = num(dEntry!.amount) * fx
              } else if (hasLineOverrides) {
                effectiveStd = grp.lines.reduce((acc, ln) => {
                  const le = drafts[lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)]
                  return acc + (le && le.amount.trim() !== '' ? num(le.amount) * fx : num(ln.standard_amount))
                }, 0)
              }
              const adjStd = effectiveStd - recDay
              const rowTone = deltaTone(adjStd)
              const isEdited = hasDateOverride || hasLineOverrides

              return (
                <Fragment key={grp.cost_date}>
                  <TableRow
                    sx={{
                      bgcolor: isEdited ? `var(--wcp-tone-${rowTone === 'neutral' ? 'info' : rowTone}-bg)` : undefined,
                      '& td': { verticalAlign: 'middle' },
                    }}
                  >
                    <TableCell sx={{ px: 0.5 }}>
                      {grp.lines.length > 0 && (
                        <IconButton
                          size="small"
                          onClick={() => toggleExpand(grp.cost_date)}
                          aria-label={`Expand ${grp.cost_date} lines`}
                        >
                          {expanded ? <ExpandLessRounded fontSize="small" /> : <ExpandMoreRounded fontSize="small" />}
                        </IconButton>
                      )}
                    </TableCell>
                    <TableCell sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, fontWeight: isEdited ? 700 : 500, whiteSpace: 'nowrap' }}>
                      {grp.cost_date}
                    </TableCell>
                    <TableCell sx={{ fontSize: 12 }}>
                      <Box fontWeight={600}>{grp.daily_cost_code || 'Recorded day'}</Box>
                      <Typography fontSize={11} color="text.secondary" noWrap sx={{ maxWidth: 220 }}>
                        {grp.section_summary || `${grp.lines.length} line(s)`} · {grp.entry_status}
                      </Typography>
                    </TableCell>
                    <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, whiteSpace: 'nowrap' }}>
                      {fmtMoney(recDay)}
                    </TableCell>
                    <TableCell align="right">
                      {hasLineOverrides ? (
                        <Typography fontSize={12} fontWeight={700} color="primary.main" sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
                          {fmtMoney(effectiveStd)} ({lineOverrides.length} line{lineOverrides.length === 1 ? '' : 's'})
                        </Typography>
                      ) : (
                        <TextField
                          size="small"
                          type="number"
                          disabled={disabled}
                          placeholder={sameCurrency ? fmtMoney(recDay) : 'Keep recorded'}
                          value={dEntry?.amount ?? ''}
                          onChange={e => setDateOverride(grp.cost_date, e.target.value)}
                          inputProps={{ step: '0.001', min: '0', style: { textAlign: 'right', fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5 } }}
                          sx={{ width: 152, bgcolor: 'background.paper', borderRadius: 1 }}
                        />
                      )}
                      {hasDateOverride && !sameCurrency && (
                        <Typography fontSize={10.5} color="text.secondary" sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
                          = {fmtMoney(effectiveStd, standardCurrency)}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell
                      align="right"
                      sx={{
                        fontFamily: 'var(--wcp-font-mono)',
                        fontSize: 12.5,
                        fontWeight: isEdited ? 700 : 400,
                        color: isEdited ? `var(--wcp-tone-${rowTone}-fg)` : 'text.disabled',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {isEdited ? fmtSignedMoney(adjStd) : '—'}
                    </TableCell>
                    <TableCell>
                      {!hasLineOverrides && (
                        <TextField
                          size="small"
                          disabled={disabled}
                          placeholder="Line invoice / remark"
                          value={dEntry?.remarks ?? ''}
                          onChange={e =>
                            setDateOverride(grp.cost_date, dEntry?.amount ?? '', { remarks: e.target.value })
                          }
                          sx={{ width: 150, bgcolor: 'background.paper', borderRadius: 1 }}
                          inputProps={{ style: { fontSize: 12.5 } }}
                        />
                      )}
                    </TableCell>
                    <TableCell sx={{ px: 0.5 }}>
                      {isEdited && !disabled && (
                        <Tooltip title="Revert date to recorded daily cost">
                          <IconButton size="small" onClick={() => clearDate(grp.cost_date)}>
                            <ClearRounded fontSize="small" />
                          </IconButton>
                        </Tooltip>
                      )}
                    </TableCell>
                  </TableRow>

                  {expanded &&
                    grp.lines.map(ln => {
                      const lk = lineDraftKey(grp.cost_date, ln.line_id, ln.rate_item_id)
                      const le = drafts[lk]
                      const lineEdited = Boolean(le && le.amount.trim() !== '')
                      const recLine = num(ln.standard_amount)
                      const effLine = lineEdited ? num(le!.amount) * fx : recLine
                      const adjLine = effLine - recLine
                      return (
                        <TableRow
                          key={lk}
                          sx={{
                            bgcolor: 'action.hover',
                            '& td': { py: 0.6, fontSize: 11.5, borderBottomStyle: 'dashed' },
                          }}
                        >
                          <TableCell />
                          <TableCell sx={{ pl: 2, color: 'text.secondary' }}>↳ line</TableCell>
                          <TableCell>
                            <Box fontWeight={600}>
                              {ln.charge_category || ln.activity_label || 'Daily line'}{' '}
                              <Chip size="small" label={ln.classification} sx={{ height: 17, fontSize: 10.5, ml: 0.5 }} />
                            </Box>
                            <Typography fontSize={10.5} color="text.secondary">
                              {[ln.section_label, ln.phase_label, ln.vendor_name].filter(Boolean).join(' · ')}
                              {num(ln.quantity) > 0 ? ` · ${ln.quantity} ${ln.quantity_unit}` : ''}
                            </Typography>
                          </TableCell>
                          <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
                            {fmtMoney(recLine)}
                          </TableCell>
                          <TableCell align="right">
                            <TextField
                              size="small"
                              type="number"
                              disabled={disabled}
                              placeholder={sameCurrency ? fmtMoney(recLine) : 'Keep line'}
                              value={le?.amount ?? ''}
                              onChange={e =>
                                setLineOverride(grp.cost_date, ln.line_id, ln.rate_item_id, e.target.value)
                              }
                              inputProps={{ step: '0.001', min: '0', style: { textAlign: 'right', fontFamily: 'var(--wcp-font-mono)', fontSize: 11.5 } }}
                              sx={{ width: 140, bgcolor: 'background.paper', borderRadius: 1 }}
                            />
                          </TableCell>
                          <TableCell
                            align="right"
                            sx={{
                              fontFamily: 'var(--wcp-font-mono)',
                              fontWeight: lineEdited ? 700 : 400,
                              color: lineEdited ? `var(--wcp-tone-${deltaTone(adjLine)}-fg)` : 'text.disabled',
                            }}
                          >
                            {lineEdited ? fmtSignedMoney(adjLine) : '—'}
                          </TableCell>
                          <TableCell>
                            <TextField
                              size="small"
                              disabled={disabled}
                              placeholder="Line note"
                              value={le?.remarks ?? ''}
                              onChange={e =>
                                setLineOverride(grp.cost_date, ln.line_id, ln.rate_item_id, le?.amount ?? '', {
                                  remarks: e.target.value,
                                })
                              }
                              sx={{ width: 140, bgcolor: 'background.paper', borderRadius: 1 }}
                              inputProps={{ style: { fontSize: 11.5 } }}
                            />
                          </TableCell>
                          <TableCell sx={{ px: 0.5 }}>
                            {lineEdited && !disabled && (
                              <IconButton
                                size="small"
                                onClick={() => setLineOverride(grp.cost_date, ln.line_id, ln.rate_item_id, '')}
                              >
                                <ClearRounded fontSize="inherit" />
                              </IconButton>
                            )}
                          </TableCell>
                        </TableRow>
                      )
                    })}
                </Fragment>
              )
            })}

            {extraDrafts.map(ex => {
              const effStd = num(ex.amount) * fx
              return (
                <TableRow
                  key={ex.key}
                  sx={{ bgcolor: 'var(--wcp-tone-info-bg)' }}
                >
                  <TableCell />
                  <TableCell sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, fontWeight: 700 }}>
                    {ex.cost_date}
                  </TableCell>
                  <TableCell sx={{ fontSize: 12 }}>
                    <Chip size="small" label="Added invoice date" color="info" variant="outlined" sx={{ height: 20, fontSize: 10.5 }} />
                  </TableCell>
                  <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, color: 'text.secondary' }}>
                    0.000
                  </TableCell>
                  <TableCell align="right">
                    <TextField
                      size="small"
                      type="number"
                      disabled={disabled}
                      value={ex.amount}
                      onChange={e => setDateOverride(ex.cost_date, e.target.value, { isExtraDate: true })}
                      inputProps={{ step: '0.001', min: '0', style: { textAlign: 'right', fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5 } }}
                      sx={{ width: 152, bgcolor: 'background.paper', borderRadius: 1 }}
                    />
                  </TableCell>
                  <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, fontWeight: 700, color: 'var(--wcp-tone-warning-fg)' }}>
                    {fmtSignedMoney(effStd)}
                  </TableCell>
                  <TableCell>
                    <TextField
                      size="small"
                      disabled={disabled}
                      placeholder="Invoice / note"
                      value={ex.remarks}
                      onChange={e => setDateOverride(ex.cost_date, ex.amount, { isExtraDate: true, remarks: e.target.value })}
                      sx={{ width: 150, bgcolor: 'background.paper', borderRadius: 1 }}
                      inputProps={{ style: { fontSize: 12.5 } }}
                    />
                  </TableCell>
                  <TableCell sx={{ px: 0.5 }}>
                    {!disabled && (
                      <IconButton size="small" onClick={() => clearDate(ex.cost_date)}>
                        <ClearRounded fontSize="small" />
                      </IconButton>
                    )}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </TableContainer>

      {/* Running sum strip */}
      <Paper
        variant="outlined"
        sx={{
          mt: 1.5,
          px: 2,
          py: 1.25,
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 2,
          bgcolor: 'background.default',
          borderRadius: 2,
        }}
      >
        <Box display="flex" gap={2.5} flexWrap="wrap" alignItems="center">
          <Box>
            <Typography fontSize={10.5} color="text.secondary" fontWeight={700} letterSpacing=".06em">
              UNCHANGED DATES
            </Typography>
            <Typography fontSize={13.5} fontWeight={600} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
              {fmtMoney(summary.unchangedSum, standardCurrency)}
            </Typography>
          </Box>
          <Typography color="text.secondary">+</Typography>
          <Box>
            <Typography fontSize={10.5} color="text.secondary" fontWeight={700} letterSpacing=".06em">
              OVERRIDDEN ({summary.overriddenDatesCount} DATE{summary.overriddenDatesCount === 1 ? '' : 'S'})
            </Typography>
            <Typography fontSize={13.5} fontWeight={600} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
              {fmtMoney(summary.overriddenSum, standardCurrency)}
            </Typography>
          </Box>
          <Typography color="text.secondary">=</Typography>
          <Box>
            <Typography fontSize={10.5} color="text.secondary" fontWeight={700} letterSpacing=".06em">
              RECONCILED ITEM TOTAL
            </Typography>
            <Typography fontSize={14.5} fontWeight={800} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
              {fmtMoney(summary.totalReconciled, standardCurrency)}
            </Typography>
          </Box>
        </Box>
        <Box textAlign="right">
          <Typography fontSize={10.5} color="text.secondary" fontWeight={700} letterSpacing=".06em">
            NET ADJUSTMENT VS RECORDED
          </Typography>
          <Typography
            fontSize={14.5}
            fontWeight={800}
            sx={{ fontFamily: 'var(--wcp-font-mono)', color: `var(--wcp-tone-${tone}-fg)` }}
          >
            {fmtSignedMoney(summary.delta, standardCurrency)}
          </Typography>
        </Box>
      </Paper>
    </Box>
  )
}
