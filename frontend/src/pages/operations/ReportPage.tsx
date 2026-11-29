/**
 * The daily report as a full page (console, figure 12).
 *
 * `/operations/reports/:id` owns the route; the register keeps the read-only
 * peek in a dialog for row-level inspection. The page body itself lives in
 * OperationsReportDetail — this wrapper only wires the route's identity and
 * the way back to the register folder the report was opened from.
 */
import { useMemo } from 'react'
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { directorySearch } from '../../components/operations/ScopeDirectory'
import OperationsReportDetail from './ReportDetail'

export default function OperationsReportPage() {
  const { id } = useParams<{ id: string }>()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const includeDeleted = params.get('view') === 'deleted'
  const back = useMemo(() => {
    const rig = params.get('rig') ?? ''
    const well = params.get('well') ?? undefined
    const scope = params.get('scope') ?? undefined
    return `/operations/reports?${directorySearch({ rig, well, scope }, includeDeleted)}`
  }, [params, includeDeleted])

  if (!id) return null
  return (
    <OperationsReportDetail
      key={id}
      id={id}
      includeDeleted={includeDeleted}
      peek={false}
      onChanged={async () => {}}
      onClose={() => navigate(back, { replace: true, state: location.state })}
    />
  )
}
