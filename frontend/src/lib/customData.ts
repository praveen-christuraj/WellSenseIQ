/**
 * Backdated Records — the typed client for `/custom-data`.
 *
 * Every dataset column is user-defined, so the grid, the filter builder and the
 * import mapping all read the column list from the API instead of hard-coding
 * fields; this module holds those shapes plus the small formatters that turn a
 * stored JSON value into what a person reads.
 */

import { api, body, uploadFiles } from './api'

// ---------------------------------------------------------------- types

export type DataType = 'text' | 'number' | 'date' | 'datetime' | 'boolean' | 'select'
export type LinkTarget = '' | 'wells' | 'rigs' | 'blocks'
export type AccessMode = 'workspace' | 'restricted'
export type ColumnSemantic = '' | 'integer' | 'quantity' | 'percentage' | 'money' | 'code'
export type DatasetStatus = 'draft' | 'active' | 'archived'
export type ImportMode = 'append' | 'update' | 'upsert' | 'replace'

export type Column = {
  id: string
  position: number
  key: string
  label: string
  data_type: DataType
  required: boolean
  is_key: boolean
  options: string
  decimals: number
  prefix: string
  suffix: string
  width: number
  default_visible: boolean
  filterable: boolean
  sortable: boolean
  agg_hint: '' | 'none' | 'sum' | 'avg' | 'min' | 'max' | 'count'
  link_target: LinkTarget
  help_text: string
  unit: string
  currency: string
  semantic: ColumnSemantic
  min_value: number | string | null
  max_value: number | string | null
  is_record_date: boolean
}

export type ImportSummary = {
  recoverable?: boolean
  id: string
  mode: string
  file_name: string
  status: string
  total_rows: number
  imported_rows: number
  skipped_rows: number
  created_by: string
  created_at: string
  schema_version: number
  inserted_rows: number
  updated_rows: number
  unchanged_rows: number
  conflict_rows: number
  deleted_rows: number
  unmatched_rows: number
  mapping: Record<string, string> | null
}

export type DatasetSummary = {
  id: string
  name: string
  slug: string
  description: string
  status: DatasetStatus
  schema_version: number
  row_count: number
  column_count: number
  link_targets: string[]
  created_by: string
  updated_by: string
  created_at: string
  updated_at: string
  last_import: ImportSummary | null
  access_mode: AccessMode
  reporting_status: string
}

export type Dataset = DatasetSummary & { columns: Column[] }

export type DeletedDataset = {
  id: string
  name: string
  status: DatasetStatus
  row_count: number
  column_count: number
  deleted_at: string | null
  deleted_by: string
}

export type Overview = {
  dataset_count: number
  draft_count: number
  archived_count: number
  row_count: number
  linked_row_count: number
  last_import_at: string | null
  last_import_file: string
}

export type StarterTemplate = {
  key: string
  name: string
  description: string
  columns: Omit<Column, 'id' | 'position'>[]
}

export type Row = {
  id: string
  row_no: number
  values: Record<string, unknown>
  links: Record<string, string>
  import_batch_id: string | null
  is_deleted: boolean
  created_by: string
  updated_by: string
  created_at: string
  updated_at: string
  revision: number
  record_date: string | null
  source_file_row: number | null
}

export type RowHistory = {
  row_id: string
  row_no: number
  revision: number
  record_date: string | null
  source_file_row: number | null
  import_batch_id: string | null
  is_deleted: boolean
  created_by: string
  updated_by: string
  created_at: string
  updated_at: string
  values: Record<string, unknown>
  entries: { id: string; at: string; actor: string; action: string; summary: string }[]
}

export type Grant = {
  id: string
  user_id: string | null
  role_id: string | null
  level: 'read' | 'write'
  created_by: string
}

export type Grants = {
  dataset_id: string
  access_mode: AccessMode
  grants: Grant[]
}

export type ReportingField = {
  key: string
  label: string
  data_type: DataType
  semantic: string
  unit: string
  currency: string
  required: boolean
  nullable: boolean
  is_key: boolean
  is_record_date: boolean
  link_target: string
  agg_hint: string
  decimals: number
  position: number
}

export type ReportingDictionary = {
  dataset_id: string
  dataset_slug: string
  dataset_name: string
  schema_version: number
  reporting_status: string
  published_schema_version: number | null
  fields: ReportingField[]
  system_fields: string[]
}

export type FilterOp =
  | 'eq' | 'ne' | 'gt' | 'gte' | 'lt' | 'lte'
  | 'contains' | 'not_contains' | 'starts_with' | 'ends_with'
  | 'in' | 'not_in' | 'between' | 'is_blank' | 'is_not_blank'

export type Filter = { column: string; operator: FilterOp; value: string; value2: string }
export type Sort = { column: string; direction: 'asc' | 'desc' }

export type RowsQuery = {
  page: number
  page_size: number
  search: string
  filters: Filter[]
  filter_logic: 'AND' | 'OR'
  sorts: Sort[]
  include_deleted: boolean
}

export type RowsPage = {
  items: Row[]
  total: number
  page: number
  page_size: number
  pages: number
}

export type ImportErrorRow = { row: number; column: string; label: string; value: string; problem: string }

export type ImportPreview = {
  file_name: string
  file_size: number
  file_sha256: string
  headers: string[]
  mapping: Record<string, string>
  total_rows: number
  valid_rows: number
  error_rows: number
  duplicate_rows: number
  errors: ImportErrorRow[]
  sample: { row: number; values: Record<string, unknown> }[]
  date_order: string
  same_file_warning: string
  schema_version: number
  live_rows: number
  replacement_token: string
}

export type ImportCommitResult = {
  import_id: string
  mode: ImportMode
  status: string
  total_rows: number
  imported_rows: number
  skipped_rows: number
  errors: ImportErrorRow[]
  duplicates: number
  links_matched: number
  same_file_warning: string
  inserted_rows: number
  updated_rows: number
  unchanged_rows: number
  conflict_rows: number
  deleted_rows: number
  replayed: boolean
}

export type Entity = {
  value: string
  row_count: number
  target_type: string
  target_id: string | null
  target_label: string
  match_status: 'auto' | 'manual' | 'ambiguous' | 'unmatched'
}

export type Entities = {
  column: string
  link_target: string
  entities: Entity[]
  matched: number
  ambiguous: number
  unmatched: number
}

/** A column as the designer edits it: no identity, position comes from the list. */
export type DraftColumn = Omit<Column, 'id' | 'position'>

export function toDrafts(columns: Column[]): DraftColumn[] {
  return columns.map(({ id: _id, position: _position, ...rest }) => rest)
}

/** The schema payload the PUT endpoint expects (SchemaPut). */
export function toSchema(drafts: DraftColumn[]): { columns: DraftColumn[] } {
  return { columns: drafts }
}

export const BASE = '/custom-data'
export const DATA_TYPES: { value: DataType; label: string }[] = [
  { value: 'text', label: 'Text' },
  { value: 'number', label: 'Number' },
  { value: 'date', label: 'Date' },
  { value: 'datetime', label: 'Date & time' },
  { value: 'boolean', label: 'Yes / No' },
  { value: 'select', label: 'Select (fixed choices)' },
]

export const LINK_TARGETS: { value: LinkTarget; label: string }[] = [
  { value: '', label: 'Not linked' },
  { value: 'wells', label: 'Wells' },
  { value: 'rigs', label: 'Rigs' },
  { value: 'blocks', label: 'Blocks' },
]

export const MODES: { value: ImportMode; label: string; help: string }[] = [
  { value: 'append', label: 'Append', help: 'Add every valid row. A row whose key already exists is skipped and reported.' },
  { value: 'update', label: 'Update by key', help: 'Only change rows that already exist (matched by the key column(s)). New keys are skipped.' },
  { value: 'upsert', label: 'Upsert', help: 'Update the rows that match by key, append the rest.' },
  { value: 'replace', label: 'Replace', help: 'Clear this dataset, then load the file exactly as it stands.' },
]

// ---------------------------------------------------------------- filters

/** Operators the filter builder offers, by column type — mirrors what the API accepts. */
export function operatorsFor(type: DataType): { value: FilterOp; label: string; needsValue: boolean; needsTwo: boolean }[] {
  const basic = [
    { value: 'eq' as FilterOp, label: 'is', needsValue: true, needsTwo: false },
    { value: 'ne' as FilterOp, label: 'is not', needsValue: true, needsTwo: false },
  ]
  const blanks = [
    { value: 'is_blank' as FilterOp, label: 'is blank', needsValue: false, needsTwo: false },
    { value: 'is_not_blank' as FilterOp, label: 'is not blank', needsValue: false, needsTwo: false },
  ]
  if (type === 'number') return [
    ...basic,
    { value: 'gt', label: '>', needsValue: true, needsTwo: false },
    { value: 'gte', label: '≥', needsValue: true, needsTwo: false },
    { value: 'lt', label: '<', needsValue: true, needsTwo: false },
    { value: 'lte', label: '≤', needsValue: true, needsTwo: false },
    { value: 'between', label: 'between', needsValue: true, needsTwo: true },
    { value: 'in', label: 'one of (a, b, c)', needsValue: true, needsTwo: false },
    ...blanks,
  ]
  if (type === 'date' || type === 'datetime') return [
    ...basic,
    { value: 'gt', label: 'after', needsValue: true, needsTwo: false },
    { value: 'gte', label: 'on or after', needsValue: true, needsTwo: false },
    { value: 'lt', label: 'before', needsValue: true, needsTwo: false },
    { value: 'lte', label: 'on or before', needsValue: true, needsTwo: false },
    { value: 'between', label: 'between', needsValue: true, needsTwo: true },
    ...blanks,
  ]
  if (type === 'boolean') return [
    { value: 'eq', label: 'is', needsValue: true, needsTwo: false },
    ...blanks,
  ]
  return [
    ...basic,
    { value: 'contains', label: 'contains', needsValue: true, needsTwo: false },
    { value: 'not_contains', label: 'does not contain', needsValue: true, needsTwo: false },
    { value: 'starts_with', label: 'starts with', needsValue: true, needsTwo: false },
    { value: 'ends_with', label: 'ends with', needsValue: true, needsTwo: false },
    { value: 'in', label: 'one of (a, b, c)', needsValue: true, needsTwo: false },
    ...blanks,
  ]
}

// ---------------------------------------------------------------- formatting

/** Stored values are canonical (ISO dates, plain numbers); this is the display layer. */
export function formatValue(column: Column, value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  let text: string
  if (column.data_type === 'number' && typeof value === 'number') {
    text = value.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: column.decimals })
  } else if (column.data_type === 'boolean') {
    text = value === true || value === 'true' ? 'Yes' : 'No'
  } else if ((column.data_type === 'date' || column.data_type === 'datetime') && typeof value === 'string') {
    // ISO → 14 Mar 2016 without touching the timezone (dates are stored, not instants).
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
    text = match
      ? `${match[3]} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(match[2]) - 1]} ${match[1]}`
        + (column.data_type === 'datetime' && value.length > 10 ? ` ${value.slice(11, 16)}` : '')
      : value
  } else {
    text = String(value)
  }
  return `${column.prefix || ''}${text}${column.suffix || ''}`
}

/** The raw string an input field should show for editing. */
export function editValue(column: Column, value: unknown): string {
  if (value === null || value === undefined) return ''
  if (column.data_type === 'boolean') return value === true || value === 'true' ? 'true' : 'false'
  return String(value)
}

/** What the API should receive from an input field, typed per column. */
export function parseEditValue(column: Column, text: string): unknown {
  const trimmed = text.trim()
  if (trimmed === '') return ''
  if (column.data_type === 'number') return trimmed
  if (column.data_type === 'boolean') return trimmed === 'true'
  return trimmed
}

// ---------------------------------------------------------------- requests

export const listDatasets = () => api<DatasetSummary[]>(`${BASE}/datasets`)

export const getDataset = (id: string) => api<Dataset>(`${BASE}/datasets/${id}`)

export const getOverview = () => api<Overview>(`${BASE}/overview`)

export const putDataset = (id: string, patch: { name?: string; description?: string; status?: DatasetStatus; access_mode?: AccessMode }) =>
  api<Dataset>(`${BASE}/datasets/${id}`, { method: 'PUT', body: body(patch) })

export const putSchema = (id: string, payload: { columns: DraftColumn[] }) =>
  api<Dataset>(`${BASE}/datasets/${id}/schema`, { method: 'PUT', body: body(payload) })

export const listDeleted = () => api<DeletedDataset[]>(`${BASE}/datasets/deleted`)

export const listTemplates = () => api<StarterTemplate[]>(`${BASE}/starter-templates`)

export function queryRows(datasetId: string, query: RowsQuery): Promise<RowsPage> {
  return api<RowsPage>(`${BASE}/datasets/${datasetId}/rows/query`, { method: 'POST', body: body(query) })
}

/** The export endpoint reads the same query, url-encoded, because downloadFile only speaks GET. */
export function exportPath(datasetId: string, format: 'csv' | 'xlsx', query: RowsQuery): string {
  return `${BASE}/datasets/${datasetId}/export/${format}?q=${encodeURIComponent(JSON.stringify(query))}`
}

/** Every row of the current view, paged — used for the client-side PDF export. */
export async function fetchAllRows(datasetId: string, query: RowsQuery, cap = 5000): Promise<Row[]> {
  const rows: Row[] = []
  let page = 1
  for (;;) {
    const result = await queryRows(datasetId, { ...query, page, page_size: 1000 })
    rows.push(...result.items)
    if (rows.length >= result.total || page >= result.pages || rows.length >= cap) break
    page += 1
  }
  return rows.slice(0, cap)
}

export function previewImport(
  datasetId: string,
  file: File,
  options: { mapping?: Record<string, string>; dateOrder?: string } = {},
): Promise<ImportPreview> {
  return uploadFiles<ImportPreview>(`${BASE}/datasets/${datasetId}/imports/preview`, [file], {
    date_order: options.dateOrder ?? '',
    mapping: JSON.stringify(options.mapping ?? {}),
  }, 'file')
}

export function commitImport(
  datasetId: string,
  file: File,
  options: {
    mapping: Record<string, string>
    mode: ImportMode
    error_policy: 'skip' | 'block'
    date_order: string
    /** Single-use token: a retry with the same payload replays the result. */
    idempotency_key?: string
    /** The preview's schema version; the commit is refused if it moved. */
    expected_schema_version?: number | null
    confirm_replace?: boolean
    expected_deletions?: number | null
  },
): Promise<ImportCommitResult> {
  const fields: Record<string, string> = {
    mapping: JSON.stringify(options.mapping),
    mode: options.mode,
    error_policy: options.error_policy,
    date_order: options.date_order,
    idempotency_key: options.idempotency_key ?? '',
    confirm_replace: options.confirm_replace ? 'true' : 'false',
  }
  if (options.expected_schema_version != null) fields.expected_schema_version = String(options.expected_schema_version)
  if (options.expected_deletions != null) fields.expected_deletions = String(options.expected_deletions)
  return uploadFiles<ImportCommitResult>(`${BASE}/datasets/${datasetId}/imports/commit`, [file], fields, 'file')
}

export const getGrants = (datasetId: string) => api<Grants>(`${BASE}/datasets/${datasetId}/grants`)

export const putGrants = (datasetId: string, grants: { user_id: string | null; role_id: string | null; level: 'read' | 'write' }[]) =>
  api<Grants>(`${BASE}/datasets/${datasetId}/grants`, { method: 'PUT', body: body({ grants }) })

export const getRowHistory = (datasetId: string, rowId: string) =>
  api<RowHistory>(`${BASE}/datasets/${datasetId}/rows/${rowId}/history`)

export const getReportingDictionary = (datasetId: string) =>
  api<ReportingDictionary>(`${BASE}/datasets/${datasetId}/reporting/dictionary`)

export const SEMANTICS: { value: ColumnSemantic; label: string }[] = [
  { value: '', label: 'Plain number' },
  { value: 'integer', label: 'Whole number' },
  { value: 'quantity', label: 'Quantity' },
  { value: 'percentage', label: 'Percentage' },
  { value: 'money', label: 'Money' },
]

export const listImports = (datasetId: string) =>
  api<{ items: ImportSummary[]; total: number }>(`${BASE}/datasets/${datasetId}/imports`)

export const getEntities = (datasetId: string, column: string) =>
  api<Entities>(`${BASE}/datasets/${datasetId}/entities?column=${encodeURIComponent(column)}`)

export const setTarget = (datasetId: string, rowId: string, payload: { column: string; value: string; target_id: string | null }) =>
  api<Entities>(`${BASE}/datasets/${datasetId}/rows/${rowId}/target`, { method: 'PUT', body: body(payload) })

export const runMatch = (datasetId: string, column: string) =>
  api<{ matched: number; ambiguous: number; unmatched: number }>(`${BASE}/datasets/${datasetId}/match`, {
    method: 'POST', body: body({ column }),
  })

export const deleteRow = (datasetId: string, rowId: string) =>
  api<void>(`${BASE}/datasets/${datasetId}/rows/${rowId}`, { method: 'DELETE' })

export const restoreRow = (datasetId: string, rowId: string) =>
  api<Row>(`${BASE}/datasets/${datasetId}/rows/${rowId}/restore`, { method: 'POST' })

/** Pickers for the manual link step — only what the caller may already read. */
export async function searchEntities(target: Exclude<LinkTarget, ''>, term: string): Promise<{ id: string; label: string; sub: string }[]> {
  if (!term.trim()) return []
  const path = target === 'wells' ? '/rig-well/wells' : target === 'rigs' ? '/rig-well/rigs' : '/rig-well/blocks'
  const items = await api<Record<string, unknown>[]>(`${path}?search=${encodeURIComponent(term)}&page_size=20`)
  return items.map(item => ({
    id: String(item.id),
    label: String(item[target === 'wells' ? 'well_name' : target === 'rigs' ? 'rig_name' : 'block_name'] ?? ''),
    sub: String(item[target === 'wells' ? 'well_code' : target === 'rigs' ? 'rig_code' : 'block_code'] ?? ''),
  }))
}
