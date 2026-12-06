/**
 * Shell board — the application frame as it ships: an accordion rail, a 56px top
 * bar, and one page rhythm underneath. Rendered from the product's own classes so
 * what you see is the CSS the app loads.
 */
import { useState, type ReactNode } from 'react'
import { Avatar, Box, Button, IconButton, Stack, Tooltip, Typography } from '@mui/material'
import {
  KeyboardArrowDownRounded, MenuRounded, SearchRounded, DarkModeOutlined, LightModeOutlined,
  HomeOutlined, NotificationsNoneRounded, SpaceDashboardRounded, WaterDropRounded, ReceiptLongRounded,
  FactoryRounded, InsightsRounded, SettingsRounded, WarehouseRounded, DescriptionRounded,
} from '@mui/icons-material'
import { Brand } from './BrandDemo'
import { useColorMode } from '../context/ThemeContext'
import './shell.css'

type Module = { label: string; icon: typeof HomeOutlined; items: string[] }

const COMMAND = [
  { label: 'Home', icon: SpaceDashboardRounded },
  { label: 'Business dashboard', icon: InsightsRounded },
]
const MODULES: Module[] = [
  { label: 'Daily cost', icon: ReceiptLongRounded, items: ['Daily sheets', 'Register', 'Elapsed hours', 'Cost analysis'] },
  { label: 'Well operations', icon: WaterDropRounded, items: ['Command centre', 'Analytics', 'Programme', 'Well path'] },
  { label: 'Mud cost', icon: FactoryRounded, items: ['Mud register', 'Reconciliation', 'KPIs'] },
  { label: 'Invoices', icon: DescriptionRounded, items: ['Invoice register', 'IDVS', 'Approvals'] },
  { label: 'Master data', icon: WarehouseRounded, items: ['Rigs', 'Wells', 'Vendors', 'Cost codes'] },
  { label: 'Settings', icon: SettingsRounded, items: ['Security', 'Numbering', 'Reports'] },
]

export function ShellBoard({ children }: { children: ReactNode }) {
  const { mode, toggle } = useColorMode()
  const [expanded, setExpanded] = useState(true)
  const [open, setOpen] = useState<string | null>('Daily cost')
  return <Box className={`demo-frame${expanded ? '' : ' demo-frame--collapsed'}`}>
    <Box component="nav" aria-label="Primary navigation (demo)" className="demo-rail">
      <Box className="rail-brand" display="flex" flexDirection="column" gap={1.5}>
        <Box display="flex" justifyContent={expanded ? 'flex-end' : 'center'}>
          <IconButton size="small" onClick={() => setExpanded(v => !v)} aria-label={expanded ? 'Collapse navigation' : 'Expand navigation'}
            sx={{ color: 'var(--wcp-rail-muted)', '&:hover': { color: 'var(--wcp-rail-text)', bgcolor: 'var(--wcp-rail-hover)' } }}>
            <MenuRounded fontSize="small"/>
          </IconButton>
        </Box>
        <Box display="flex" justifyContent={expanded ? 'flex-start' : 'center'}><Brand compact={!expanded}/></Box>
      </Box>
      {expanded && <Box className="rail-workspace">
        <Typography className="rail-workspace__label">Workspace</Typography>
        <Typography className="rail-workspace__name">Achara Energy Services</Typography>
      </Box>}
      <Box className="rail-scroll" sx={{ py: .5 }}>
        <Box className="rail-nav">
          {expanded && <Typography component="div" className="rail-section-label">Command</Typography>}
          {COMMAND.map(item => <button key={item.label} type="button" className={`rail-item${item.label === 'Home' ? ' rail-item--active' : ''}`}>
            <span className="rail-item__icon"><item.icon sx={{ fontSize: 19 }}/></span>
            {expanded && <span className="rail-item__label">{item.label}</span>}
          </button>)}
          {expanded && <Typography component="div" className="rail-section-label">Work</Typography>}
          {MODULES.map(module => {
            const isOpen = open === module.label
            return <Box key={module.label}>
              <button type="button" className={`rail-item${isOpen ? ' rail-item--parent-active' : ''}`}
                onClick={() => setOpen(isOpen ? null : module.label)} aria-expanded={isOpen}>
                <span className="rail-item__icon"><module.icon sx={{ fontSize: 19 }}/></span>
                {expanded && <>
                  <span className="rail-item__label">{module.label}</span>
                  <span className={`demo-chev${isOpen ? ' demo-chev--open' : ''}`}><KeyboardArrowDownRounded sx={{ fontSize: 17 }}/></span>
                </>}
              </button>
              {expanded && isOpen && <div className="rail-children" role="group" aria-label={`${module.label} pages`}>
                {module.items.map((item, index) => <button key={item} type="button" className={`rail-child${index === 0 ? ' rail-child--active' : ''}`}>
                  <span className="rail-child__dot" aria-hidden="true"/><span>{item}</span>
                </button>)}
              </div>}
            </Box>
          })}
        </Box>
      </Box>
    </Box>
    <Box className="demo-main">
      <Box component="header" className="app-topbar" sx={{ position: 'sticky', top: 0, zIndex: 1100 }}>
        <Box display="flex" alignItems="center" gap={{ xs: 1, sm: 1.5 }} sx={{ minHeight: { xs: 54, sm: 56 }, px: { xs: 1.5, sm: 2.5, lg: 3 } }}>
          <Tooltip title="Toggle navigation"><IconButton size="small" aria-label="Toggle navigation"><MenuRounded/></IconButton></Tooltip>
          <Box minWidth={0} sx={{ flex: 1 }}>
            <nav className="breadcrumb-trail" aria-label="Breadcrumb">
              <span className="crumb"><HomeOutlined sx={{ fontSize: 13 }}/> WellSenseIQ</span>
              <span className="sep">/</span>
              <span>Daily cost</span>
              <span className="sep">/</span>
              <span className="current">Register</span>
            </nav>
          </Box>
          <Stack direction="row" alignItems="center" gap={{ xs: .5, sm: 1 }} ml="auto">
            <Button size="small" variant="outlined" startIcon={<SearchRounded sx={{ fontSize: 17 }}/>}
              sx={{ minWidth: { xs: 34, sm: 190 }, justifyContent: { xs: 'center', sm: 'flex-start' }, borderColor: 'divider', color: 'text.secondary', bgcolor: 'background.paper' }}>
              <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' }, flex: 1, textAlign: 'left', fontWeight: 500 }}>Search pages…</Box>
            </Button>
            <Tooltip title="Notifications"><IconButton size="small" aria-label="Notifications"><NotificationsNoneRounded sx={{ fontSize: 20 }}/></IconButton></Tooltip>
            <Tooltip title={mode === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}>
              <IconButton onClick={toggle} size="small" aria-label="Toggle color theme" sx={{ color: 'text.secondary' }}>
                {mode === 'light' ? <DarkModeOutlined sx={{ fontSize: 20 }}/> : <LightModeOutlined sx={{ fontSize: 20 }}/>}
              </IconButton>
            </Tooltip>
            <Box sx={{ width: '1px', height: 24, bgcolor: 'divider', mx: .5, display: { xs: 'none', sm: 'block' } }}/>
            <Stack direction="row" alignItems="center" gap={1}>
              <Avatar sx={{ width: 30, height: 30, bgcolor: 'var(--wcp-accent-surface)', color: 'var(--wcp-accent-fg)', fontSize: 11.5, fontWeight: 700, border: '1px solid var(--wcp-accent-border)' }}>AO</Avatar>
              <Box sx={{ display: { xs: 'none', md: 'block' }, lineHeight: 1.25 }}>
                <Typography sx={{ fontSize: 12, fontWeight: 700 }}>Ada Okafor</Typography>
                <Typography sx={{ fontSize: 10.5, color: 'text.secondary' }}>Achara Energy</Typography>
              </Box>
              <KeyboardArrowDownRounded sx={{ color: 'text.secondary', fontSize: 17 }}/>
            </Stack>
          </Stack>
        </Box>
      </Box>
      <Box component="main" sx={{ flexGrow: 1, minWidth: 0 }}>{children}</Box>
    </Box>
  </Box>
}
