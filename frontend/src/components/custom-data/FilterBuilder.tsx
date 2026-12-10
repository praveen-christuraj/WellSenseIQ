import { useMemo, useState } from 'react'
import {
  Box, Button, Chip, MenuItem, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material'
import { AddRounded } from '@mui/icons-material'
import { operatorsFor, type Column, type Filter, type FilterOp } from '../../lib/customData'

/**
 * The filter builder (§5.4): pick a column, an operator and a value; the
 * applied filters show as removable chips with an AND/OR switch. Only
 * `filterable` columns are offered, and the operator list follows the column's
 * type so a date never asks for "contains".
 */
export function FilterBuilder({ columns, filters, logic, onChange }: {
  columns: Column[]
  filters: Filter[]
  logic: 'AND' | 'OR'
  onChange: (filters: Filter[], logic: 'AND' | 'OR') => void
}) {
  const filterable = useMemo(() => columns.filter(column => column.filterable), [columns])
  const [columnKey, setColumnKey] = useState('')
  const [op, setOp] = useState<FilterOp | ''>('')
  const [value, setValue] = useState('')
  const [value2, setValue2] = useState('')

  const active = filterable.find(column => column.key === columnKey)
  const operators = active ? operatorsFor(active.data_type) : []
  const opMeta = operators.find(item => item.value === op) ?? operators[0]

  const pickColumn = (key: string) => {
    setColumnKey(key)
    const column = filterable.find(item => item.key === key)
    const first = column ? operatorsFor(column.data_type)[0] : null
    setOp(first ? first.value : 'eq')
    setValue(''); setValue2('')
  }

  const add = () => {
    if (!active || !op || !opMeta) return
    if (opMeta.needsValue && !value.trim()) return
    onChange([...filters, { column: active.key, operator: op, value: value.trim(), value2: opMeta.needsTwo ? value2.trim() : '' }], logic)
    setValue(''); setValue2('')
  }

  const chipLabel = (filter: Filter) => {
    const column = columns.find(item => item.key === filter.column)
    const meta = operatorsFor(column?.data_type ?? 'text').find(item => item.value === filter.operator)
    const shown = filter.operator === 'between' ? `${filter.value} → ${filter.value2}` : filter.value
    return `${column?.label ?? filter.column} ${meta?.label ?? filter.operator}${meta?.needsValue ? ` ${shown}` : ''}`
  }

  return <Box display="grid" gap={1}>
    {filters.length > 0 && <Box display="flex" gap={.75} flexWrap="wrap" alignItems="center">
      {filters.map((filter, index) => <Chip
        key={`${filter.column}-${filter.operator}-${index}`}
        size="small" variant="outlined" label={chipLabel(filter)}
        onDelete={() => onChange(filters.filter((_, i) => i !== index), logic)}
      />)}
      <ToggleButtonGroup size="small" exclusive value={logic}
        onChange={(_event, next: 'AND' | 'OR') => next && onChange(filters, next)}>
        <ToggleButton value="AND">Match all</ToggleButton>
        <ToggleButton value="OR">Match any</ToggleButton>
      </ToggleButtonGroup>
      <Button size="small" onClick={() => onChange([], logic)}>Clear</Button>
    </Box>}

    <Box display="flex" gap={1} flexWrap="wrap" alignItems="flex-start">
      <TextField select size="small" label="Column" value={columnKey} sx={{ minWidth: 170 }}
        onChange={event => pickColumn(event.target.value)}>
        <MenuItem value=""><em>Choose…</em></MenuItem>
        {filterable.map(column => <MenuItem key={column.key} value={column.key}>{column.label}</MenuItem>)}
      </TextField>
      <TextField select size="small" label="Condition" value={op} sx={{ minWidth: 170 }} disabled={!active}
        onChange={event => setOp(event.target.value as FilterOp)}>
        {operators.map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}
      </TextField>
      {opMeta?.needsValue && (active?.data_type === 'date' || active?.data_type === 'datetime')
        ? <>
          <TextField size="small" type="date" label="From" value={value} sx={{ width: 160 }}
            onChange={event => setValue(event.target.value)} InputLabelProps={{ shrink: true }}/>
          {opMeta.needsTwo && <TextField size="small" type="date" label="To" value={value2} sx={{ width: 160 }}
            onChange={event => setValue2(event.target.value)} InputLabelProps={{ shrink: true }}/>}
        </>
        : opMeta?.needsValue && active?.data_type === 'boolean'
          ? <TextField select size="small" label="Value" value={value} sx={{ width: 140 }}
              onChange={event => setValue(event.target.value)}>
              <MenuItem value="true">Yes</MenuItem><MenuItem value="false">No</MenuItem>
            </TextField>
          : opMeta?.needsValue && <>
            <TextField size="small" label={opMeta.needsTwo ? 'From' : 'Value'} value={value} sx={{ minWidth: 150 }}
              onChange={event => setValue(event.target.value)}
              onKeyDown={event => { if (event.key === 'Enter') add() }}/>
            {opMeta.needsTwo && <TextField size="small" label="To" value={value2} sx={{ minWidth: 150 }}
              onChange={event => setValue2(event.target.value)}
              onKeyDown={event => { if (event.key === 'Enter') add() }}/>}
          </>}
      <Tooltip title={opMeta?.needsValue && !value.trim() ? 'Enter a value first' : ''}>
        <span><Button size="small" variant="outlined" startIcon={<AddRounded/>} disabled={!active || (opMeta?.needsValue && !value.trim())} onClick={add}>
          Add filter
        </Button></span>
      </Tooltip>
    </Box>
    {!filterable.length && <Typography fontSize={11.5} color="text.secondary">No filterable columns in this dataset.</Typography>}
  </Box>
}
