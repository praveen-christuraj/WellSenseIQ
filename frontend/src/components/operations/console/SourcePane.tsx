/**
 * SourcePane — the left half of the extraction review (figure 16).
 *
 * Renders one page of the filed document through the B4 endpoint and shades the
 * stored `source_bbox` regions when they carry coordinates. It never invents a
 * picture: when this server cannot rasterize (or the document keeps no stored
 * image) it says so and the engineer verifies against the text evidence.
 */
import { useEffect, useState } from 'react'
import { Alert, Box, CircularProgress, IconButton, Typography } from '@mui/material'
import { ChevronLeftRounded, ChevronRightRounded, ZoomInRounded, ZoomOutRounded } from '@mui/icons-material'
import { opsDocumentPageUrl } from '../../../lib/operations'
import { Eyebrow } from './figures'

export type SourceBox = { key: string; label?: string; flagged: boolean }

function parseBBox(raw: string | undefined): { x: number; y: number; width: number; height: number } | null {
  if (!raw) return null
  const match = /(-?\d+(?:\.\d+)?)[,;\s]+(-?\d+(?:\.\d+)?)[,;\s]+(-?\d+(?:\.\d+)?)[,;\s]+(-?\d+(?:\.\d+)?)/.exec(raw.trim())
  if (!match) return null
  const [x0, y0, x1, y1] = [Number(match[1]), Number(match[2]), Number(match[3]), Number(match[4])]
  if (![x0, y0, x1, y1].every(Number.isFinite)) return null
  return { x: Math.min(x0, x1), y: Math.min(y0, y1), width: Math.abs(x1 - x0), height: Math.abs(y1 - y0) }
}

export function SourcePane({
  documentId,
  pageCount,
  defaultPage = 1,
  boxes,
  caption,
}: {
  documentId: string
  /** Total pages in the document (for the pager bounds). */
  pageCount: number
  defaultPage?: number
  /** Boxes to shade, keyed by line; only those whose bbox parses get drawn. */
  boxes?: SourceBox[] & { raw?: string }[]
  caption?: string
}) {
  const [page, setPage] = useState(defaultPage)
  const [zoom, setZoom] = useState(1)
  const [url, setUrl] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    let objectUrl: string | null = null
    setLoading(true)
    setError('')
    setUrl(null)
    opsDocumentPageUrl(documentId, page)
      .then((created) => {
        objectUrl = created
        if (cancelled) { URL.revokeObjectURL(created); return }
        setUrl(created)
      })
      .catch((e: Error) => { if (!cancelled) setError(e.message) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [documentId, page])

  const bounded = (next: number) => Math.max(1, Math.min(Math.max(1, pageCount), next))

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
      <Box
        sx={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1,
          px: 1.5, py: 0.75, borderBottom: '1px solid', borderColor: 'divider',
        }}
      >
        <Box minWidth={0}>
          <Eyebrow>Source page {page} of {Math.max(1, pageCount)}</Eyebrow>
          {caption && (
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', fontSize: 9.8, mt: 0.25 }}>
              {caption}
            </Typography>
          )}
        </Box>
        <Box display="flex" alignItems="center" gap={0.25}>
          <IconButton size="small" aria-label="Previous page" onClick={() => setPage((p) => bounded(p - 1))} disabled={page <= 1}>
            <ChevronLeftRounded fontSize="small" />
          </IconButton>
          <Typography component="span" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 9.6 }}>{page} / {Math.max(1, pageCount)}</Typography>
          <IconButton size="small" aria-label="Next page" onClick={() => setPage((p) => bounded(p + 1))} disabled={page >= pageCount}>
            <ChevronRightRounded fontSize="small" />
          </IconButton>
          <IconButton size="small" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>
            <ZoomOutRounded fontSize="small" />
          </IconButton>
          <IconButton size="small" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(3, z + 0.25))}>
            <ZoomInRounded fontSize="small" />
          </IconButton>
        </Box>
      </Box>
      <Box sx={{ flex: 1, overflow: 'auto', minHeight: 0, bgcolor: 'action.hover', display: 'grid', placeItems: 'start center', p: 1.5 }}>
        {loading && <CircularProgress size={22} sx={{ mt: 6 }} aria-label="Rendering page" />}
        {!loading && error && (
          <Alert severity="info" sx={{ maxWidth: 420, mt: 2 }}>
            {error}
            <Box component="span" sx={{ display: 'block', mt: 0.5, fontSize: 11 }}>
              Verify each line below against the stored text evidence instead of the picture.
            </Box>
          </Alert>
        )}
        {!loading && !error && url && (
          <Box sx={{ position: 'relative', width: `${zoom * 100}%`, maxWidth: 'none' }}>
            <Box
              component="img"
              src={url}
              alt={`Source page ${page}`}
              sx={{ width: '100%', display: 'block', borderRadius: 1, boxShadow: 1, bgcolor: '#fff' }}
            />
            {(boxes ?? []).map((box, index) => {
              const parsed = parseBBox((box as { raw?: string }).raw)
              if (!parsed) return null
              return (
                <Box
                  key={box.key ?? index}
                  title={box.label ?? 'flagged line'}
                  sx={{
                    position: 'absolute', pointerEvents: 'none',
                    left: `${parsed.x}%`, top: `${parsed.y}%`, width: `${parsed.width}%`, height: `${parsed.height}%`,
                    border: box.flagged ? '2px solid #C29344' : '2px solid #15515B',
                    background: box.flagged ? 'rgba(194, 147, 68, 0.22)' : 'rgba(21, 81, 91, 0.14)',
                    borderRadius: '2px',
                  }}
                />
              )
            })}
          </Box>
        )}
      </Box>
    </Box>
  )
}
