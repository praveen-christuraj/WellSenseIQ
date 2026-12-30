import { useState } from 'react'
import {
  Alert, Box, Button, Checkbox, Chip, Divider, IconButton, MenuItem, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material'
import {
  AddRounded, ArrowDownwardOutlined, ArrowUpwardOutlined, CloseRounded, LockOutlined,
} from '@mui/icons-material'
import {
  DATA_TYPES, LINK_TARGETS, SEMANTICS, type Column, type ColumnSemantic, type DataType, type LinkTarget,
} from '../../lib/customData'

/** Draft column: the builder works on plain objects, the page saves the list. */
export type DraftColumn = Omit<Column, 'id' | 'position'>

let draftSeq = 0
export function blankColumn(): DraftColumn {
  draftSeq += 1
  return {
    key: `column_${draftSeq}`, label: `Column ${draftSeq}`, data_type: 'text',
    required: false, is_key: false, options: '', decimals: 2, prefix: '', suffix: '',
    width: 0, default_visible: true, filterable: true, sortable: true, agg_hint: '',
    link_target: '', help_text: '', unit: '', currency: '', semantic: '',
    min_value: null, max_value: null, is_record_date: false,
  }
}

const KEY_PATTERN = /^[a-z][a-z0-9_]*$/

/**
 * The designer's column list (§4.1): label, key, type and the rules that make
 * a column a key, a link or a measure. Keys and types are visually locked once
 * the dataset holds rows — the API refuses those edits anyway, and the control
 * should not promise what the server will reject.
 */
export function ColumnBuilder({ columns, frozen, onChange }: {
  columns: DraftColumn[]
  frozen: boolean
  onChange: (columns: DraftColumn[]) => void
}) {
  const [openHelp, setOpenHelp] = useState<string>('')

  const update = (index: number, patch: Partial<DraftColumn>) => {
    const next = columns.map((column, i) => (i === index ? { ...column, ...patch } : column))
    onChange(next)
  }
  const move = (index: number, delta: number) => {
    const target = index + delta
    if (target < 0 || target >= columns.length) return
    const next = [...columns]
    ;[next[index], next[target]] = [next[target], next[index]]
    onChange(next)
  }
  const remove = (index: number) => onChange(columns.filter((_, i) => i !== index))

  const duplicateKeys = columns
    .map(column => column.key)
    .filter((key, index, all) => all.indexOf(key) !== index)
  const badKeys = columns.filter(column => !KEY_PATTERN.test(column.key))
  const keyCount = columns.filter(column => column.is_key).length

  return <Box display="grid" gap={1.25}>
    {columns.length === 0 && <Alert severity="info">Add at least one column. A column with a lowercase key is how imports and filters address it.</Alert>}
    {duplicateKeys.length > 0 && <Alert severity="error">Duplicate column key{duplicateKeys.length > 1 ? 's' : ''}: {Array.from(new Set(duplicateKeys)).join(', ')}</Alert>}
    {badKeys.length > 0 && <Alert severity="error">Keys must start with a lowercase letter and use only lowercase letters, numbers and underscores: {badKeys.map(column => column.key).join(', ')}</Alert>}

    {columns.map((column, index) => {
      const typeLocked = frozen
      return <Box key={index} sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: 1.25, bgcolor: 'background.paper' }}>
        <Box display="flex" gap={1} alignItems="flex-start" flexWrap="wrap">
          <TextField
            label="Label" size="small" value={column.label} sx={{ minWidth: 180, flex: 1 }}
            onChange={event => update(index, { label: event.target.value })}
            inputProps={{ maxLength: 120 }}
          />
          <TextField
            label="Key" size="small" value={column.key} sx={{ minWidth: 150 }}
            disabled={frozen}
            helperText={frozen ? 'Locked while rows exist' : 'lowercase_with_underscores'}
            onChange={event => update(index, { key: event.target.value.trim().toLowerCase() })}
            InputProps={frozen ? { endAdornment: <LockOutlined sx={{ fontSize: 14, color: 'text.disabled' }}/> } : undefined}
          />
          <TextField
            select label="Type" size="small" value={column.data_type} sx={{ minWidth: 160 }}
            disabled={typeLocked}
            onChange={event => update(index, { data_type: event.target.value as DataType })}
          >
            {DATA_TYPES.map(type => <MenuItem key={type.value} value={type.value}>{type.label}</MenuItem>)}
          </TextField>
          <Box display="flex" alignItems="center" gap={.5} pt={.5}>
            <Tooltip title={frozen && column.is_key ? 'Keys cannot change while rows exist' : 'The key column(s) identify a row across imports'}>
              <span><Checkbox size="small" checked={column.is_key} disabled={frozen}
                onChange={event => update(index, { is_key: event.target.checked })}/></span>
            </Tooltip>
            <Typography fontSize={11.5} color="text.secondary" mr={.5}>Key</Typography>
            <Checkbox size="small" checked={column.required}
              onChange={event => update(index, { required: event.target.checked })}/>
            <Typography fontSize={11.5} color="text.secondary" mr={.5}>Required</Typography>
            <Tooltip title={column.data_type === 'date' || column.data_type === 'datetime'
              ? 'The business date of the row, kept apart from import time (one per dataset)'
              : 'The record date must be a date column'}>
              <span><Checkbox size="small" checked={column.is_record_date}
                disabled={column.data_type !== 'date' && column.data_type !== 'datetime'}
                onChange={event => {
                  const checked = event.target.checked
                  onChange(columns.map((candidate, i) => i === index
                    ? { ...candidate, is_record_date: checked }
                    : checked ? { ...candidate, is_record_date: false } : candidate))
                }}/></span>
            </Tooltip>
            <Typography fontSize={11.5} color="text.secondary" mr={.5}>Record date</Typography>
            <Checkbox size="small" checked={column.default_visible}
              onChange={event => update(index, { default_visible: event.target.checked })}/>
            <Typography fontSize={11.5} color="text.secondary">Shown</Typography>
          </Box>
          <Box display="flex" gap={.25} pt={.4}>
            <IconButton size="small" disabled={index === 0} onClick={() => move(index, -1)} aria-label="Move up"><ArrowUpwardOutlined sx={{ fontSize: 16 }}/></IconButton>
            <IconButton size="small" disabled={index === columns.length - 1} onClick={() => move(index, 1)} aria-label="Move down"><ArrowDownwardOutlined sx={{ fontSize: 16 }}/></IconButton>
            <IconButton size="small" color="error" disabled={frozen && columns.length <= 1}
              onClick={() => remove(index)} aria-label="Remove column"><CloseRounded sx={{ fontSize: 16 }}/></IconButton>
          </Box>
        </Box>

        <Divider sx={{ my: 1 }}/>
        <Box display="flex" gap={1} flexWrap="wrap" alignItems="center">
          <TextField
            select label="Links to" size="small" value={column.link_target} sx={{ minWidth: 150 }}
            disabled={column.data_type !== 'text' && column.data_type !== 'select'}
            onChange={event => update(index, { link_target: event.target.value as LinkTarget })}
          >
            {LINK_TARGETS.map(target => <MenuItem key={target.value} value={target.value}>{target.label}</MenuItem>)}
          </TextField>
          {column.data_type === 'select' && <TextField
            label="Choices (one per line)" size="small" multiline minRows={1} maxRows={4} sx={{ minWidth: 200, flex: 1 }}
            value={column.options} onChange={event => update(index, { options: event.target.value })}
          />}
          {column.data_type === 'number' && <>
            <TextField label="Decimals" size="small" type="number" sx={{ width: 90 }} value={column.decimals}
              inputProps={{ min: 0, max: 8 }}
              onChange={event => update(index, { decimals: Math.max(0, Math.min(8, Number(event.target.value) || 0)) })}/>
            <TextField label="Prefix" size="small" sx={{ width: 90 }} value={column.prefix} inputProps={{ maxLength: 10 }}
              onChange={event => update(index, { prefix: event.target.value })}/>
            <TextField label="Suffix" size="small" sx={{ width: 90 }} value={column.suffix} inputProps={{ maxLength: 10 }}
              onChange={event => update(index, { suffix: event.target.value })}/>
            <TextField select label="Meaning" size="small" sx={{ minWidth: 140 }} value={column.semantic}
              onChange={event => update(index, { semantic: event.target.value as ColumnSemantic })}>
              {SEMANTICS.map(item => <MenuItem key={item.value || 'plain'} value={item.value}>{item.label}</MenuItem>)}
            </TextField>
            <TextField label="Unit" size="small" sx={{ width: 100 }} value={column.unit} inputProps={{ maxLength: 40 }}
              helperText="e.g. days, bbl" onChange={event => update(index, { unit: event.target.value })}/>
            {column.semantic === 'money' && <TextField label="Currency" size="small" sx={{ width: 100 }}
              value={column.currency} inputProps={{ maxLength: 10 }} helperText="e.g. USD"
              onChange={event => update(index, { currency: event.target.value })}/>}
            <TextField label="Min" size="small" type="number" sx={{ width: 110 }}
              value={column.min_value ?? ''} inputProps={{ step: 'any' }}
              onChange={event => {
                const text = event.target.value
                update(index, { min_value: text === '' ? null : text })
              }}/>
            <TextField label="Max" size="small" type="number" sx={{ width: 110 }}
              value={column.max_value ?? ''} inputProps={{ step: 'any' }}
              onChange={event => {
                const text = event.target.value
                update(index, { max_value: text === '' ? null : text })
              }}/>
            <TextField select label="Aggregation" size="small" sx={{ minWidth: 130 }} value={column.agg_hint}
              onChange={event => update(index, { agg_hint: event.target.value as Column['agg_hint'] })}>
              <MenuItem value="">None</MenuItem>
              <MenuItem value="sum">Sum</MenuItem>
              <MenuItem value="avg">Average</MenuItem>
              <MenuItem value="min">Min</MenuItem>
              <MenuItem value="max">Max</MenuItem>
            </TextField>
          </>}
          <ToggleButtonGroup size="small" exclusive value={[
            ...(column.filterable ? ['filter'] : []), ...(column.sortable ? ['sort'] : []),
          ]} onChange={(_event, next: string[]) => update(index, {
            filterable: next.includes('filter'), sortable: next.includes('sort'),
          })}>
            <ToggleButton value="filter">Filterable</ToggleButton>
            <ToggleButton value="sort">Sortable</ToggleButton>
          </ToggleButtonGroup>
          <Button size="small" onClick={() => setOpenHelp(openHelp === column.key ? '' : column.key)}>
            {openHelp === column.key ? 'Hide help' : 'Help text'}
          </Button>
        </Box>
        {openHelp === column.key && <TextField
          fullWidth size="small" sx={{ mt: 1 }} placeholder="Shown as a hint in the grid and the import mapping"
          value={column.help_text} inputProps={{ maxLength: 200 }}
          onChange={event => update(index, { help_text: event.target.value })}
        />}
        {column.link_target && <Box mt={.75}>
          <Chip size="small" variant="outlined" color="info"
            label={`Matches existing ${column.link_target} by code, then by an unambiguous name — never creates one.`}/>
        </Box>}
      </Box>
    })}

    <Box>
      <Button variant="outlined" startIcon={<AddRounded/>} onClick={() => onChange([...columns, blankColumn()])}>
        Add column
      </Button>
      {keyCount === 0 && columns.length > 0 && <Typography fontSize={11.5} color="text.secondary" mt={.75}>
        No key column yet — imports can still append, but Update by key and Upsert need one.
      </Typography>}
      {keyCount > 1 && <Typography fontSize={11.5} color="text.secondary" mt={.75}>
        {keyCount} key columns form a composite business key — a row is identified by the combination,
        so several lines can share a well and date as long as the full key differs.
      </Typography>}
    </Box>
  </Box>
}
