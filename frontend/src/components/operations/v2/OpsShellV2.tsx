import { useMemo, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  Box,
  Button,
  Chip,
  Dialog,
  DialogContent,
  Divider,
  InputAdornment,
  List,
  ListItemButton,
  ListItemText,
  Menu,
  MenuItem,
  Select,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import {
  AccessTime,
  ExpandMore,
  Search,
  SpaceDashboard,
} from '@mui/icons-material'
import { useAuth } from '../../../context/AuthContext'
import type { OpsScopeReference, Scope } from '../../../lib/operations'
import { useLiveWatClock } from './OpsContext'

type NavItem = {
  id: string
  label: string
  to: string
  match: (pathname: string) => boolean
  perm?: string | string[]
}

const PRIMARY_NAV: NavItem[] = [
  {
    id: 'command',
    label: 'Command Centre',
    to: '/operations',
    match: (p) => p === '/operations' || p === '/operations/',
    perm: 'ops-dashboard:read',
  },
  {
    id: 'reports',
    label: 'Daily Reports',
    to: '/operations/reports',
    match: (p) => p.startsWith('/operations/reports'),
    perm: 'ops-report:read',
  },
  {
    id: 'plans',
    label: 'Programme',
    to: '/operations/plans',
    match: (p) => p.startsWith('/operations/plans'),
    perm: 'ops-plan:read',
  },
  {
    id: 'elapsed-days',
    label: 'Elapsed days',
    to: '/operations/elapsed-days',
    match: (p) => p.startsWith('/operations/elapsed-days'),
    perm: 'ops-report:read',
  },
  {
    id: 'summary',
    label: 'Operation summary',
    to: '/operations/summary',
    match: (p) => p.startsWith('/operations/summary'),
    perm: 'ops-report:read',
  },
  {
    id: 'well-path',
    label: 'Well Path',
    to: '/operations/well-path',
    match: (p) => p.startsWith('/operations/well-path'),
    perm: ['ops-dashboard:read', 'ops-report:read', 'ops-analytics:read'],
  },
  {
    id: 'analytics',
    label: 'Analytics',
    to: '/operations/analytics',
    match: (p) => p.startsWith('/operations/analytics'),
    perm: 'ops-analytics:read',
  },
  {
    id: 'documents',
    label: 'Documents',
    to: '/operations/documents',
    match: (p) => p.startsWith('/operations/documents'),
    perm: 'ops-doc:read',
  },
]

const MORE_NAV: NavItem[] = [
  {
    id: 'library',
    label: 'Code Library & Rules',
    to: '/operations/library',
    match: (p) => p.startsWith('/operations/library'),
    perm: 'ops-master:read',
  },
  {
    id: 'calculation',
    label: 'Engineering Calculation',
    to: '/operations/calculation',
    match: (p) => p.startsWith('/operations/calculation'),
    perm: 'ops-dashboard:read',
  },
  {
    id: 'guide',
    label: 'Operations Guide & Study',
    to: '/operations/guide',
    match: (p) => p.startsWith('/operations/guide'),
    perm: ['ops-report:read', 'ops-plan:read', 'ops-doc:read', 'ops-master:read'],
  },
  {
    id: 'settings',
    label: 'Operations Settings',
    to: '/operations/settings',
    match: (p) => p.startsWith('/operations/settings'),
    perm: 'ops-settings:read',
  },
]

export type OpsShellScopeControl = {
  reference: OpsScopeReference | null
  rigId: string
  wellId: string
  scope: '' | Scope
  onRigChange: (rigId: string) => void
  onWellChange: (wellId: string) => void
  onScopeChange: (scope: '' | Scope) => void
  allowAllScope?: boolean
}

export function OpsShellV2({
  eyebrow,
  title,
  facts,
  actions,
  scopeControl,
  hideSubNav = false,
  fullHeight = false,
  children,
}: {
  eyebrow?: ReactNode
  title: ReactNode
  facts?: ReactNode
  actions?: ReactNode
  scopeControl?: OpsShellScopeControl
  hideSubNav?: boolean
  fullHeight?: boolean
  children: ReactNode
}) {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { can } = useAuth()
  const watClock = useLiveWatClock()

  const [moreAnchor, setMoreAnchor] = useState<HTMLElement | null>(null)
  const [jumpOpen, setJumpOpen] = useState(false)
  const [jumpQuery, setJumpQuery] = useState('')

  const hasPerm = (perm?: string | string[]) => {
    if (!perm) return true
    return Array.isArray(perm) ? perm.some((p) => can(p)) : can(perm)
  }

  const primaryItems = useMemo(() => PRIMARY_NAV.filter((i) => hasPerm(i.perm)), [can])
  const moreItems = useMemo(() => MORE_NAV.filter((i) => hasPerm(i.perm)), [can])
  const moreActive = moreItems.some((i) => i.match(pathname))

  const availableWells = useMemo(() => {
    const wells = scopeControl?.reference?.wells ?? []
    if (!scopeControl?.rigId) return wells
    return wells.filter((w) => w.rig_id === scopeControl.rigId)
  }, [scopeControl?.reference, scopeControl?.rigId])

  const jumpTargets = useMemo(() => {
    const q = jumpQuery.trim().toLowerCase()
    const pages = [...primaryItems, ...moreItems].map((item) => ({
      key: `page-${item.id}`,
      label: item.label,
      meta: item.to,
      action: () => {
        navigate(item.to)
        setJumpOpen(false)
      },
    }))
    const wells = (scopeControl?.reference?.wells ?? []).map((w) => ({
      key: `well-${w.id}`,
      label: `${w.well_code} · ${w.well_name}`,
      meta: scopeControl ? 'Switch active well context' : 'Open well in Command Centre',
      action: () => {
        if (scopeControl) {
          scopeControl.onWellChange(w.id)
        } else {
          navigate(`/operations?well_id=${encodeURIComponent(w.id)}`)
        }
        setJumpOpen(false)
      },
    }))
    const all = [...pages, ...wells]
    if (!q) return all
    return all.filter((entry) => `${entry.label} ${entry.meta}`.toLowerCase().includes(q))
  }, [jumpQuery, moreItems, navigate, primaryItems, scopeControl])

  return (
    <Box
      className="ops-v2"
      sx={
        fullHeight
          ? { height: 'calc(var(--wcp-screen-h) - 64px)', overflow: 'hidden' }
          : undefined
      }
    >
      {/* Persistent Top Operations Telemetry Ribbon */}
      {!hideSubNav && (
        <Box
          component="nav"
          aria-label="Well Operations modules"
          className="ops-no-print"
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 1.25,
            px: { xs: 1.5, md: 2.5 },
            py: 0.9,
            bgcolor: 'var(--ops-surface-1)',
            borderBottom: '1px solid var(--ops-border)',
            position: 'sticky',
            top: 0,
            zIndex: 12,
          }}
        >
          {/* Module Pills */}
          <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
            {primaryItems.map((item) => {
              const active = item.match(pathname)
              return (
                <Button
                  key={item.id}
                  size="small"
                  onClick={() => navigate(item.to)}
                  aria-current={active ? 'page' : undefined}
                  sx={{
                    px: 1.25,
                    py: 0.55,
                    minHeight: 30,
                    fontSize: 12.5,
                    fontWeight: active ? 700 : 600,
                    color: active ? 'var(--ops-cyan)' : 'var(--ops-text-secondary)',
                    bgcolor: active ? 'var(--ops-cyan-soft)' : 'transparent',
                    border: '1px solid',
                    borderColor: active ? 'var(--ops-cyan)' : 'transparent',
                    '&:hover': {
                      bgcolor: active ? 'var(--ops-cyan-soft)' : 'var(--ops-hover)',
                      color: 'var(--ops-text)',
                    },
                  }}
                >
                  {item.label}
                </Button>
              )
            })}
            {moreItems.length > 0 && (
              <>
                <Button
                  size="small"
                  endIcon={<ExpandMore sx={{ fontSize: 16 }} />}
                  onClick={(e) => setMoreAnchor(e.currentTarget)}
                  sx={{
                    px: 1.2,
                    py: 0.55,
                    minHeight: 30,
                    fontSize: 12.5,
                    fontWeight: moreActive ? 700 : 600,
                    color: moreActive ? 'var(--ops-cyan)' : 'var(--ops-text-secondary)',
                    bgcolor: moreActive ? 'var(--ops-cyan-soft)' : 'transparent',
                    border: '1px solid',
                    borderColor: moreActive ? 'var(--ops-cyan)' : 'transparent',
                  }}
                >
                  Engineering & Admin
                </Button>
                <Menu
                  anchorEl={moreAnchor}
                  open={Boolean(moreAnchor)}
                  onClose={() => setMoreAnchor(null)}
                >
                  {moreItems.map((item) => (
                    <MenuItem
                      key={item.id}
                      selected={item.match(pathname)}
                      onClick={() => {
                        setMoreAnchor(null)
                        navigate(item.to)
                      }}
                    >
                      {item.label}
                    </MenuItem>
                  ))}
                </Menu>
              </>
            )}
          </Stack>

          {/* Right Live WAT Badge & Quick Jump */}
          <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
            <Button
              size="small"
              variant="outlined"
              startIcon={<SpaceDashboard sx={{ fontSize: 15 }} />}
              onClick={() => {
                setJumpQuery('')
                setJumpOpen(true)
              }}
              sx={{
                minHeight: 28,
                px: 1.2,
                borderColor: 'var(--ops-border-strong)',
                color: 'var(--ops-text-secondary)',
                fontSize: 12.5,
                fontWeight: 600,
              }}
            >
              Quick jump
            </Button>
            <Chip
              size="small"
              icon={<AccessTime sx={{ fontSize: 14, color: 'var(--ops-cyan) !important' }} />}
              label={watClock}
              className="ops2-mono"
              sx={{
                bgcolor: 'var(--ops-surface-2)',
                border: '1px solid var(--ops-border)',
                color: 'var(--ops-text)',
                fontSize: 11.5,
                fontWeight: 600,
                height: 28,
              }}
            />
          </Stack>
        </Box>
      )}

      {/* Optional Contextual Rig / Well / Scope Ribbon */}
      {scopeControl && (
        <Box
          className="ops-no-print"
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 1.5,
            px: { xs: 1.5, md: 2.5 },
            py: 1,
            bgcolor: 'var(--ops-surface-2)',
            borderBottom: '1px solid var(--ops-border)',
          }}
        >
          <Stack direction="row" spacing={1.25} alignItems="center" flexWrap="wrap" useFlexGap>
            <Typography className="ops2-eyebrow" sx={{ mr: 0.5 }}>
              Active Context
            </Typography>
            <Select
              size="small"
              displayEmpty
              value={scopeControl.rigId}
              onChange={(e) => scopeControl.onRigChange(String(e.target.value))}
              aria-label="Filter by rig"
              sx={{ minWidth: 165, height: 32, fontSize: 12.5 }}
            >
              <MenuItem value="">All rigs</MenuItem>
              {(scopeControl.reference?.rigs ?? []).map((r) => (
                <MenuItem key={r.id} value={r.id}>
                  {r.display_name || `${r.rig_code} · ${r.rig_name}`}
                </MenuItem>
              ))}
            </Select>
            <Select
              size="small"
              displayEmpty
              value={scopeControl.wellId}
              onChange={(e) => scopeControl.onWellChange(String(e.target.value))}
              aria-label="Select well"
              sx={{ minWidth: 230, height: 32, fontSize: 12.5 }}
            >
              <MenuItem value="">All wells in fleet</MenuItem>
              {availableWells.map((w) => (
                <MenuItem key={w.id} value={w.id}>
                  {w.well_code} · {w.well_name}
                </MenuItem>
              ))}
            </Select>
            <ToggleButtonGroup
              size="small"
              exclusive
              value={scopeControl.scope}
              onChange={(_, val) => {
                if (val === null && !scopeControl.allowAllScope) return
                scopeControl.onScopeChange((val ?? '') as '' | Scope)
              }}
              aria-label="Operation scope"
              sx={{
                height: 32,
                '& .MuiToggleButton-root': {
                  px: 1.4,
                  fontSize: 12.5,
                  fontWeight: 700,
                  textTransform: 'none',
                  borderColor: 'var(--ops-border-strong)',
                  color: 'var(--ops-text-secondary)',
                  '&.Mui-selected': {
                    bgcolor: 'var(--ops-cyan-soft)',
                    color: 'var(--ops-cyan)',
                    borderColor: 'var(--ops-cyan)',
                  },
                },
              }}
            >
              {scopeControl.allowAllScope !== false && <ToggleButton value="">All</ToggleButton>}
              <ToggleButton value="drilling">Drilling</ToggleButton>
              <ToggleButton value="completion">Completion</ToggleButton>
            </ToggleButtonGroup>
          </Stack>
        </Box>
      )}

      {/* Page Header Band */}
      <Box
        component="header"
        sx={{
          display: 'flex',
          alignItems: 'flex-start',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 2,
          px: { xs: 1.5, md: 2.5 },
          py: 1.75,
          bgcolor: 'var(--ops-surface-1)',
          borderBottom: '1px solid var(--ops-border)',
        }}
      >
        <Box minWidth={0} flex="1 1 360px">
          {eyebrow && (
            <Box className="ops2-eyebrow" sx={{ mb: 0.4 }}>
              {eyebrow}
            </Box>
          )}
          <Typography component="h1" className="ops2-title">
            {title}
          </Typography>
          {facts && (
            <Box
              sx={{
                mt: 0.65,
                display: 'flex',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: 1.25,
                color: 'var(--ops-text-secondary)',
                fontSize: 12.5,
              }}
            >
              {facts}
            </Box>
          )}
        </Box>
        {actions && (
          <Stack
            direction="row"
            spacing={1}
            alignItems="center"
            flexWrap="wrap"
            useFlexGap
            sx={{ pt: 0.25 }}
          >
            {actions}
          </Stack>
        )}
      </Box>

      {/* Main Content Canvas */}
      <Box
        sx={
          fullHeight
            ? {
                flex: 1,
                minHeight: 0,
                display: 'flex',
                flexDirection: 'column',
                overflow: 'hidden',
              }
            : {
                flex: 1,
                minWidth: 0,
                px: { xs: 1.5, md: 2.5 },
                py: 2,
                display: 'flex',
                flexDirection: 'column',
                gap: 2,
              }
        }
      >
        {children}
      </Box>

      {/* Operations Quick Jump Palette */}
      <Dialog open={jumpOpen} onClose={() => setJumpOpen(false)} maxWidth="sm" fullWidth>
        <Box sx={{ p: 1.5, borderBottom: '1px solid var(--ops-border)' }}>
          <TextField
            autoFocus
            fullWidth
            size="small"
            placeholder="Jump to Well Operations view or well code..."
            value={jumpQuery}
            onChange={(e) => setJumpQuery(e.target.value)}
            slotProps={{
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <Search fontSize="small" />
                  </InputAdornment>
                ),
              },
            }}
          />
        </Box>
        <DialogContent sx={{ p: 0, maxHeight: 380 }}>
          <List dense>
            {jumpTargets.map((item) => (
              <ListItemButton key={item.key} onClick={item.action}>
                <ListItemText
                  primary={item.label}
                  secondary={item.meta}
                  slotProps={{
                    primary: { fontWeight: 600, fontSize: 13.5 },
                    secondary: { fontSize: 12.5 },
                  }}
                />
              </ListItemButton>
            ))}
            {jumpTargets.length === 0 && (
              <Box p={3} textAlign="center">
                <Typography variant="body2" color="text.secondary">
                  No matching Operations module or well.
                </Typography>
              </Box>
            )}
          </List>
        </DialogContent>
        <Divider />
        <Box px={2} py={1} display="flex" justifyContent="flex-end">
          <Button size="small" onClick={() => setJumpOpen(false)}>
            Close
          </Button>
        </Box>
      </Dialog>
    </Box>
  )
}
