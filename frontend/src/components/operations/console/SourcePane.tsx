/**
 * SourcePane — the left half of the extraction review (figure 16).
 *
 * Renders one page of the filed document through the B4 endpoint and shades any
 * stored `source_bbox` regions whose coordinate format is understood. It never
 * invents a box: most current parsers retain a page/row citation but not spatial
 * coordinates, so the pane says when a highlight is unavailable.
 */
import { useEffect, useMemo, useState } from 'react'
import { Alert, Box, CircularProgress, IconButton, Typography } from '@mui/material'
import { ChevronLeftRounded, ChevronRightRounded, ZoomInRounded, ZoomOutRounded } from '@mui/icons-material'
import { opsDocumentPageUrl } from '../../../lib/operations'
import { Eyebrow } from './figures'

export type SourceBox = { key: string; label?: string; flagged: boolean; raw?: string; page?: number }

type ParsedBBox = { x: number; y: number; width: number; height: number }

/** Coordinates are stored as normalized x0,y0,x1,y1 values on a 0–100 page scale. */
function parseBBox(raw: string | undefined): ParsedBBox | null {
  if (!raw) return null
  const match = /^\s*(-?\d+(?:\.\d+)?)[,;\s]+(-?\d+(?:\.\d+)?)[,;\s]+(-?\d+(?:\.\d+)?)[,;\s]+(-?\d+(?:\.\d+)?)\s*$/.exec(raw)
  if (!match) return null
  const [x0, y0, x1, y1] = [Number(match[1]), Number(match[2]), Number(match[3]), Number(match[4])]
  if (![x0, y0, x1, y1].every(Number.isFinite)) return null
  if ([x0, y0, x1, y1].some((value) => value < 0 || value > 100)) return null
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
  /** Fallback count from the extracted lines; PDF response headers can refine it. */
  pageCount: number
  /** The source page of the selected line. Changing it follows row selection. */
  defaultPage?: number
  /** Source citations for lines on the current page; coordinates are optional. */
  boxes?: SourceBox[]
  caption?: string
}) {
  const fallbackCount = Math.max(1, pageCount)
  const [page, setPage] = useState(Math.max(1, Math.min(fallbackCount, defaultPage)))
  const [resolvedCount, setResolvedCount] = useState<number | null>(null)
  const [zoom, setZoom] = useState(1)
  const [url, setUrl] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const totalPages = resolvedCount ?? fallbackCount

  const sourceBoxes = useMemo(
    () => (boxes ?? []).filter((box) => box.page === undefined || box.page === page),
    [boxes, page],
  )
  const drawableBoxes = useMemo(
    () => sourceBoxes.flatMap((box) => {
      const bounds = parseBBox(box.raw)
      return bounds ? [{ box, bounds }] : []
    }),
    [sourceBoxes],
  )

  useEffect(() => {
    // Keep the extracted citation, even if it is outside the actual PDF. The
    // resulting 404 and page-count header expose a bad citation instead of
    // silently showing a different page as if it were the source.
    setPage(Math.max(1, defaultPage))
  }, [defaultPage, documentId])

  useEffect(() => {
    setResolvedCount(null)
  }, [documentId])

  useEffect(() => {
    let cancelled = false
    let objectUrl: string | null = null
    setLoading(true)
    setError('')
    setUrl(null)
    opsDocumentPageUrl(documentId, page)
      .then((image) => {
        objectUrl = image.url
        if (cancelled) { URL.revokeObjectURL(image.url); return }
        if (image.pageCount) setResolvedCount(image.pageCount)
        setUrl(image.url)
      })
      .catch((e: Error & { pageCount?: number | null }) => {
        if (!cancelled) {
          if (e.pageCount) setResolvedCount(e.pageCount)
          setError(e.message)
        }
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [documentId, page])

  const bounded = (next: number) => Math.max(1, Math.min(totalPages, next))

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
      <Box
        sx={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1,
          px: 1.75, py: 1, borderBottom: '1px solid var(--ops-border, rgba(128,128,128,0.22))',
        }}
      >
        <Box minWidth={0}>
          <Eyebrow sx={{ fontSize: '11.5px' }}>Source page {page} of {totalPages}</Eyebrow>
          {caption && (
            <Typography color="text.secondary" sx={{ display: 'block', fontSize: 12, mt: 0.25 }}>
              {caption}
            </Typography>
          )}
        </Box>
        <Box display="flex" alignItems="center" gap={0.25}>
          <IconButton size="small" aria-label="Previous page" onClick={() => setPage((p) => bounded(p - 1))} disabled={page <= 1}>
            <ChevronLeftRounded fontSize="small" />
          </IconButton>
          <Typography component="span" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12, px: 0.5 }}>{page} / {totalPages}</Typography>
          <IconButton size="small" aria-label="Next page" onClick={() => setPage((p) => bounded(p + 1))} disabled={page >= totalPages}>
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
          <>
            <Box sx={{ position: 'relative', width: `${zoom * 100}%`, maxWidth: 'none' }}>
              <Box
                component="img"
                src={url}
                alt={`Source page ${page}`}
                sx={{ width: '100%', display: 'block', borderRadius: 1, boxShadow: 1, bgcolor: '#fff' }}
              />
              {drawableBoxes.map(({ box, bounds }) => (
                <Box
                  key={box.key}
                  title={box.label ?? 'source line'}
                  aria-hidden="true"
                  sx={{
                    position: 'absolute', pointerEvents: 'none',
                    left: `${bounds.x}%`, top: `${bounds.y}%`, width: `${bounds.width}%`, height: `${bounds.height}%`,
                    border: '2px solid', borderColor: box.flagged ? 'warning.main' : 'primary.main',
                    bgcolor: box.flagged ? 'warning.main' : 'primary.main', opacity: 0.2,
                    borderRadius: '2px',
                  }}
                />
              ))}
            </Box>
            {sourceBoxes.length > 0 && drawableBoxes.length === 0 && (
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', width: `${zoom * 100}%`, mt: 0.75 }}>
                The parser retained the source page/row citation but not a text-box position. No highlight has been invented.
              </Typography>
            )}
          </>
        )}
      </Box>
    </Box>
  )
}
