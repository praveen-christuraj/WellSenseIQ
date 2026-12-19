import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  Alert, Avatar, Box, Button, Drawer, IconButton, ListItemIcon, ListItemText, Menu, MenuItem,
  Snackbar, TextField, Tooltip, Typography, useMediaQuery, useTheme,
} from '@mui/material'
import {
  DashboardOutlined, PeopleOutline, AdminPanelSettingsOutlined, VpnKeyOutlined, KeyboardArrowDownRounded,
  LogoutRounded, AccountTreeOutlined, LightModeOutlined, DarkModeOutlined, MenuRounded, HistoryOutlined,
  DataObjectOutlined, DeleteOutlineRounded, HourglassBottomOutlined, TableChartOutlined,
  StorefrontOutlined, DescriptionOutlined, BuildOutlined, GridViewOutlined, PrecisionManufacturingOutlined,
  OpacityOutlined, ListAltOutlined, BusinessOutlined, PublicOutlined, TaskAltOutlined, RequestQuoteOutlined,
  InsightsOutlined, SettingsOutlined, StorageOutlined, PlaylistAddCheckRounded, WaterDropOutlined,
  AssessmentOutlined, LocalGasStationOutlined, ScienceOutlined, Inventory2Outlined, ScheduleRounded,
  FactCheckOutlined, SecurityRounded, NotificationsOutlined, TuneRounded, BackupOutlined, HomeOutlined,
  ReceiptLongOutlined, ContentCopyOutlined, SupportAgentOutlined, TimelineOutlined, SearchRounded,
  SpaceDashboardOutlined, HubOutlined, BalanceOutlined, InboxOutlined, SyncOutlined,
  AccountBalanceWalletOutlined, WarningAmberOutlined,
} from '@mui/icons-material'
import Brand, { BrandIcon } from './Brand'
import CommandSearch from './CommandSearch'
import { FormDialog, ErrorMessage } from './Common'
import { api, body } from '../lib/api'
import { APP_NAME, pageTitle } from '../lib/appInfo'
import { useAuth } from '../context/AuthContext'
import { useColorMode } from '../context/ThemeContext'
import NotificationBell from './NotificationBell'
import { layout as shell } from '../designSystem'
import { dashboardLinks } from '../lib/moduleAccess'
import { DIGITAL_APPROVAL_PERMISSIONS } from '../lib/invoiceProcessing'

type NavItem = { label: string; path: string; icon: typeof DashboardOutlined; permission?: string; anyOf?: string[]; requires?: string[] }
type NavModule = { label: string; icon: typeof DashboardOutlined; items: NavItem[] }

const modules: NavModule[] = [
  { label: 'Master data', icon: DataObjectOutlined, items: [
    { label: 'Overview', path: '/master-data', icon: DataObjectOutlined, permission: 'master-data:read' },
    { label: 'Master data', path: '/master-data/records', icon: TableChartOutlined, permission: 'master-data:read' },
    { label: 'Services', path: '/master-data/services', icon: BuildOutlined, permission: 'master-data:read' },
    { label: 'Vendors', path: '/master-data/vendors', icon: StorefrontOutlined, permission: 'master-data:read' },
    { label: 'PO/SO Orders', path: '/master-data/po-so-orders', icon: DescriptionOutlined, permission: 'master-data:read' },
    { label: 'Tangibles', path: '/master-data/tangibles', icon: PrecisionManufacturingOutlined, permission: 'master-data:read' },
    { label: 'Consumables', path: '/master-data/consumables', icon: OpacityOutlined, permission: 'master-data:read' },
    { label: 'Catalogue lists', path: '/master-data/catalogue-lists', icon: ListAltOutlined, permission: 'master-data:read' },
    { label: 'Deleted entries', path: '/master-data/deleted', icon: DeleteOutlineRounded, permission: 'master-data:read' },
  ] },
  { label: 'Invoices', icon: ReceiptLongOutlined, items: [
    { label: 'Invoice Dashboard', path: '/invoice-processing', icon: DashboardOutlined, permission: 'invoice-processing:read' },
    { label: 'Invoice Inbox', path: '/invoice-processing/inbox', icon: InboxOutlined, permission: 'invoice-processing:read' },
    { label: 'Invoice Register', path: '/invoice-processing/all-invoices', icon: TableChartOutlined, permission: 'invoice-processing:read' },
    { label: 'IDVS Processing', path: '/invoice-processing/register', icon: ReceiptLongOutlined, permission: 'invoice-processing:read' },
    { label: 'My Approvals', path: '/invoice-processing/approvals', icon: FactCheckOutlined, anyOf: [...DIGITAL_APPROVAL_PERMISSIONS] },
    { label: 'Workflow Tracker', path: '/invoice-processing/workflow-tracker', icon: TimelineOutlined, permission: 'invoice-processing:read' },
    { label: 'Payment Register', path: '/invoice-processing/payments', icon: AccountBalanceWalletOutlined, permission: 'invoice-processing:read' },
    { label: 'Epicor Reconciliation', path: '/invoice-processing/reconciliation', icon: SyncOutlined, permission: 'invoice-processing:read' },
    { label: 'Vendor Statements', path: '/invoice-processing/statements', icon: DescriptionOutlined, permission: 'invoice-processing:read' },
    { label: 'Ageing Analysis', path: '/invoice-processing/ageing', icon: HourglassBottomOutlined, permission: 'invoice-processing:read' },
    { label: 'Exceptions and Disputes', path: '/invoice-processing/exceptions', icon: WarningAmberOutlined, permission: 'invoice-processing:read' },
    { label: 'Reports and Analytics', path: '/invoice-processing/reports', icon: AssessmentOutlined, permission: 'invoice-processing:read' },
    { label: 'Configuration', path: '/invoice-processing/configuration', icon: TuneRounded, permission: 'invoice-processing:configure' },
  ] },
  { label: 'Rigs & wells', icon: BusinessOutlined, items: [
    { label: 'Overview', path: '/rig-well', icon: BusinessOutlined, permission: 'rig-well:read' },
    { label: 'Blocks', path: '/rig-well/blocks', icon: GridViewOutlined, permission: 'rig-well:read' },
    { label: 'Rigs', path: '/rig-well/rigs', icon: BusinessOutlined, permission: 'rig-well:read' },
    { label: 'Wells', path: '/rig-well/wells', icon: PublicOutlined, permission: 'rig-well:read' },
    { label: 'Wellbore Settings', path: '/rig-well/wellbore-settings', icon: TuneRounded, permission: 'rig-well:read' },
    { label: 'Well sub activities', path: '/rig-well/sub-activities', icon: TaskAltOutlined, permission: 'rig-well:read' },
    { label: 'Deleted entries', path: '/rig-well/deleted', icon: DeleteOutlineRounded, permission: 'rig-well:read' },
  ] },
  { label: 'AFE & cost', icon: DescriptionOutlined, items: [
    { label: 'Overview', path: '/afe', icon: DashboardOutlined, permission: 'afe:read' },
    { label: 'AFE & cost estimation', path: '/afe/register', icon: DescriptionOutlined, permission: 'afe:read' },
    { label: 'Reusable costing sets', path: '/costing-sets', icon: PlaylistAddCheckRounded, permission: 'costing-sets:read' },
    { label: 'Reusable templates', path: '/record-templates', icon: ContentCopyOutlined, permission: 'template:read' },
  ] },
  { label: 'Daily cost', icon: RequestQuoteOutlined, items: [
    { label: 'Daily cost register', path: '/daily-cost', icon: RequestQuoteOutlined, permission: 'daily-cost:read' },
    { label: 'Mud Cost Analysis', path: '/daily-cost/mud-cost-analysis', icon: WaterDropOutlined, permission: 'daily-cost:read' },
    { label: 'Cost Reconciliation', path: '/daily-cost/reconciliation', icon: BalanceOutlined, permission: 'daily-cost:read' },
    { label: 'LIH Cost Register', path: '/daily-cost/lih-register', icon: PlaylistAddCheckRounded, permission: 'daily-cost:read' },
    { label: 'Fuel Cost Register', path: '/daily-cost/fuel-cost-register', icon: LocalGasStationOutlined, permission: 'daily-cost:read' },
    { label: 'NDT Inspection Register', path: '/daily-cost/ndt-inspections', icon: FactCheckOutlined, permission: 'daily-cost:read' },
    { label: 'Elapsed hours', path: '/daily-cost/elapsed-hours', icon: HourglassBottomOutlined, permission: 'daily-cost:read' },
    { label: 'Well Cost Analysis', path: '/daily-cost/analysis', icon: InsightsOutlined, permission: 'daily-cost:read' },
  ] },
  { label: 'Well operations', icon: InsightsOutlined, items: [
    { label: 'Command centre', path: '/operations', icon: DashboardOutlined, permission: 'ops-dashboard:read' },
    { label: 'Plans & timeline', path: '/operations/plans', icon: AssessmentOutlined, permission: 'ops-plan:read' },
    { label: 'Daily reports', path: '/operations/reports', icon: ScheduleRounded, permission: 'ops-report:read' },
    { label: 'Elapsed days', path: '/operations/elapsed-days', icon: HourglassBottomOutlined, permission: 'ops-report:read' },
    { label: 'Operation summary', path: '/operations/summary', icon: TableChartOutlined, permission: 'ops-report:read' },
    { label: 'Analytics', path: '/operations/analytics', icon: InsightsOutlined, permission: 'ops-analytics:read' },
    { label: 'Well path', path: '/operations/well-path', icon: TimelineOutlined, anyOf: ['ops-dashboard:read', 'ops-report:read', 'ops-analytics:read'] },
    { label: 'Documents', path: '/operations/documents', icon: DescriptionOutlined, permission: 'ops-doc:read' },
    { label: 'Code library', path: '/operations/library', icon: ListAltOutlined, permission: 'ops-master:read' },
    { label: 'Ask & guide', path: '/operations/guide', icon: SupportAgentOutlined, anyOf: ['ops-report:read', 'ops-plan:read', 'ops-doc:read', 'ops-master:read'] },
    { label: 'Settings', path: '/operations/settings', icon: SettingsOutlined, permission: 'ops-settings:read' },
  ] },
  // Backdated records: historical workbooks as datasets. Its group sits before
  // Reports because correlating imported history with live data leads there.
  { label: 'Backdated records', icon: HistoryOutlined, items: [
    { label: 'Overview', path: '/backdated', icon: HistoryOutlined, permission: 'custom-data:read' },
  ] },
  { label: 'Reports', icon: AssessmentOutlined, items: [
    { label: 'Overview', path: '/reports', icon: AssessmentOutlined, anyOf: ['rig-well:read', 'afe:read', 'daily-cost:read', 'report-builder:read', 'custom-reports:read'] },
    { label: 'Cost Intelligence', path: '/reports/cost-intelligence', icon: InsightsOutlined, permission: 'cost-intelligence:read' },
    { label: 'Report Builder', path: '/reports/builder', icon: TuneRounded, anyOf: ['report-builder:read', 'report-builder:create', 'report-builder:update'] },
    { label: 'Custom Reports', path: '/reports/custom', icon: AssessmentOutlined, permission: 'custom-reports:read' },
    { label: 'Well-wise cost comparisons', path: '/reports/well-cost-comparison', icon: InsightsOutlined, requires: ['rig-well:read'], anyOf: ['afe:read', 'daily-cost:read'] },
    { label: 'Consumption and losses', path: '/reports/consumption-losses', icon: WaterDropOutlined, permission: 'daily-cost:read' },
    { label: 'Mud chemicals usage', path: '/reports/mud-chemicals-usage', icon: ScienceOutlined, permission: 'daily-cost:read' },
    { label: 'Drill bits usage', path: '/reports/drill-bits-usage', icon: PrecisionManufacturingOutlined, permission: 'daily-cost:read' },
    { label: 'Tangibles usage', path: '/reports/tangibles-usage', icon: Inventory2Outlined, permission: 'daily-cost:read' },
    { label: 'Service-wise cost', path: '/reports/service-wise-cost', icon: BuildOutlined, permission: 'daily-cost:read' },
    { label: 'Vendor/company-wise cost', path: '/reports/vendor-wise-cost', icon: StorefrontOutlined, permission: 'daily-cost:read' },
    { label: 'NPT/UPA report', path: '/reports/npt-upa', icon: ScheduleRounded, permission: 'daily-cost:read' },
  ] },
  // One Workspace group instead of three one-screen rail groups (User Management,
  // Other Managements, Help & Guide). Every route stays; `⌘K` also reaches each
  // page directly, and the breadcrumb names the page, not the group.
  { label: 'Workspace', icon: SettingsOutlined, items: [
    { label: 'Overview', path: '/other-management', icon: DashboardOutlined, anyOf: ['audit:read', 'database-browser:read', 'tasks:read', 'backup:read'] },
    { label: 'Users', path: '/users', icon: PeopleOutline, permission: 'users:read' },
    { label: 'Roles', path: '/roles', icon: AdminPanelSettingsOutlined, permission: 'roles:read' },
    { label: 'Permissions', path: '/permissions', icon: VpnKeyOutlined, permission: 'permissions:read' },
    { label: 'Assignments', path: '/assignments', icon: AccountTreeOutlined, permission: 'assignments:write', requires: ['users:read', 'roles:read', 'permissions:read'] },
    // The reset queue is readable with security:password-reset alone, so a reviewer
    // reaches the page without needing the wider register capability.
    { label: 'Security centre', path: '/security', icon: SecurityRounded, anyOf: ['security:read', 'security:password-reset', 'security:unlock'] },
    { label: 'Audit Log', path: '/other-management/audit', icon: HistoryOutlined, permission: 'audit:read' },
    { label: 'Task Manager', path: '/other-management/tasks', icon: TaskAltOutlined, permission: 'tasks:read' },
    { label: 'Notifications', path: '/other-management/notifications', icon: NotificationsOutlined },
    { label: 'Database Browser', path: '/other-management/database', icon: StorageOutlined, permission: 'database-browser:read' },
    // Backup & Recovery opens for anybody who can do any of its actions; each
    // button inside is separately gated by its own capability.
    { label: 'Backup & Recovery', path: '/other-management/backup', icon: BackupOutlined, anyOf: ['backup:read', 'backup:create', 'backup:delete', 'backup:settings', 'backup:restore-request', 'backup:restore-approve', 'backup:restore-execute'] },
    { label: 'Ask the guide', path: '/assistant', icon: SupportAgentOutlined, permission: 'assistant:read' },
  ] },
]

/**
 * Pages that live under a register route but deserve their own name in the top
 * bar and the tab title. Longest prefix wins, so the order here matters.
 */
const DETAIL_LABELS: { prefix: string; label: string }[] = [
  { prefix: '/invoice-processing/canonical/', label: 'Invoice workspace' },
  { prefix: '/invoice-processing/idvs/', label: 'IDVS entry & output' },
  { prefix: '/afe/estimate/', label: 'AFE cost estimate' },
  { prefix: '/daily-cost/entries/', label: 'Daily cost sheet' },
  { prefix: '/daily-cost/analysis/', label: 'Well cost analysis' },
  { prefix: '/reports/builder/', label: 'Report designer' },
  { prefix: '/reports/custom/', label: 'Custom report' },
  { prefix: '/reports/custom-report/', label: 'Custom report' },
  { prefix: '/operations/reports/', label: 'Daily operations report' },
  { prefix: '/other-management/database/', label: 'Table view' },
  { prefix: '/backdated/datasets/', label: 'Dataset' },
]

function initials(name?: string) {
  return (name ?? '').split(' ').filter(Boolean).map(value => value[0]).slice(0, 2).join('').toUpperCase() || '—'
}

export default function Layout() {
  const { user, can, logout } = useAuth()
  const { mode, toggle } = useColorMode()
  const mui = useTheme()
  const desktop = useMediaQuery(mui.breakpoints.up('md'))
  const navigate = useNavigate()
  const location = useLocation()
  const [moduleAnchor, setModuleAnchor] = useState<{ el: HTMLElement; module: NavModule } | null>(null)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [navExpanded, setNavExpanded] = useState(() => localStorage.getItem('wcp-nav-expanded') !== 'false')
  const [openModules, setOpenModules] = useState<string[]>([])
  const [accountAnchor, setAccountAnchor] = useState<null | HTMLElement>(null)
  const [passwordDialog, setPasswordDialog] = useState(false)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [passwordError, setPasswordError] = useState('')
  const [savingPassword, setSavingPassword] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const [apiNotice, setApiNotice] = useState<{ message: string; status: number } | null>(null)
  const [commandSearchOpen, setCommandSearchOpen] = useState(false)

  const changePassword = async () => {
    setSavingPassword(true)
    setPasswordError('')
    try {
      await api('/auth/change-password', { method: 'POST', body: body({ current_password: currentPassword, new_password: newPassword }) })
      setPasswordDialog(false)
      setCurrentPassword('')
      setNewPassword('')
      await logout()
    } catch (error) {
      setPasswordError((error as Error).message)
    } finally {
      setSavingPassword(false)
    }
  }

  const visible = (item: NavItem) => (!item.permission || can(item.permission)) && (!item.anyOf || item.anyOf.some(can)) && (!item.requires || item.requires.every(can))
  // Which dashboards this account may open. The rule lives in `lib/moduleAccess`
  // so the rail, the landing redirect and the route guards cannot disagree; the
  // Costing link keeps the exact capability it had before, so no existing reader
  // loses it on upgrade.
  const dashboards = dashboardLinks(can)
  const dashboardEntries = [
    { key: 'costing', label: 'Costing Dashboard', path: '/business-dashboard', icon: HomeOutlined, show: dashboards.costing },
    { key: 'operations', label: 'Operations Dashboard', path: '/operations-dashboard', icon: SpaceDashboardOutlined, show: dashboards.operations },
    { key: 'combined', label: 'Portfolio Overview', path: '/combined-dashboard', icon: HubOutlined, show: dashboards.combined },
    // The generic overview is not a rail group, but it is still the landing page
    // for an account that may open no dashboard at all; such an account keeps a
    // Home entry so the rail is never a dead end. Everyone else reaches it from ⌘K.
    { key: 'home', label: 'Home overview', path: '/dashboard', icon: HomeOutlined, show: !dashboards.costing && !dashboards.operations && !dashboards.combined },
  ]
  const activeDashboard = dashboardEntries.find(entry => location.pathname.startsWith(entry.path))?.key ?? ''
  const modulesForUser = useMemo(
    () => modules.map(module => ({ ...module, items: module.items.filter(visible) })).filter(module => module.items.length > 0),
    [user], // eslint-disable-line react-hooks/exhaustive-deps
  )
  const searchableDestinations = useMemo(() => [
    ...dashboardEntries.filter(entry => entry.show).map(entry => ({ label: entry.label, path: entry.path, group: 'Command' })),
    ...modulesForUser.flatMap(module => module.items.map(item => ({ label: item.label, path: item.path, group: module.label }))),
    // The generic overview is a fallback home, not a rail group: reachable from ⌘K
    // when the rail already carries a real dashboard (otherwise it is the Home entry).
    ...(dashboards.costing || dashboards.operations || dashboards.combined
      ? [{ label: 'Home overview', path: '/dashboard', group: 'Workspace' }]
      : []),
  ], [modulesForUser, dashboards.costing, dashboards.operations, dashboards.combined])
  const currentModule = modulesForUser.find(module => module.items.some(item => location.pathname === item.path || location.pathname.startsWith(`${item.path}/`)))
  const currentItem = modulesForUser.flatMap(module => module.items)
    .filter(item => location.pathname === item.path || location.pathname.startsWith(`${item.path}/`))
    .sort((a, b) => b.path.length - a.path.length)[0]
  const detailLabel = DETAIL_LABELS.find(entry => location.pathname.startsWith(entry.prefix))?.label
  const dashboardLabel = dashboardEntries.find(entry => entry.key === activeDashboard)?.label ?? ''
  const pageLabel = detailLabel ?? currentItem?.label ?? (dashboardLabel || (location.pathname === '/' ? 'Home' : 'Workspace'))
  const sectionLabel = currentModule?.label ?? (dashboardLabel ? 'Home' : location.pathname === '/' ? 'Workspace' : 'Workspace')

  useEffect(() => { localStorage.setItem('wcp-nav-expanded', String(navExpanded)) }, [navExpanded])
  useEffect(() => {
    // Fiori's side nav expects a short visible list, not every route at once. The
    // module you are in is disclosed; the rest are one line each and reachable with
    // a click (or by name through ⌘K). No route is removed.
    if (currentModule) setOpenModules([currentModule.label])
    setMobileOpen(false)
  }, [location.pathname, currentModule?.label]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    // One pop-up per distinct message: background polling must not stack duplicates,
    // and a repeated failure keeps a single readable notice on screen.
    const show = (event: Event) => {
      const detail = (event as CustomEvent<{ message?: string; status?: number }>).detail
      const message = detail?.message?.trim()
      if (!message || detail?.status === 401) return
      setApiNotice(current => current?.message === message ? current : { message, status: detail?.status ?? 0 })
    }
    window.addEventListener('api-error', show)
    return () => window.removeEventListener('api-error', show)
  }, [])
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 6)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setCommandSearchOpen(true)
      }
    }
    window.addEventListener('keydown', onShortcut)
    return () => window.removeEventListener('keydown', onShortcut)
  }, [])
  useEffect(() => {
    document.title = pageTitle(detailLabel ?? (dashboardLabel || currentItem?.label || (location.pathname === '/' ? 'Home' : undefined)))
  }, [detailLabel, dashboardLabel, currentItem?.label, location.pathname])

  // An accordion: one module's pages are open at a time, so the rail is never a
  // 73-link scroll. Collapsing the open module leaves the group as a single line.
  const toggleModule = (label: string) => setOpenModules(values => values.includes(label) ? [] : [label])
  const go = (path: string) => { navigate(path); setMobileOpen(false); setModuleAnchor(null) }

  const navWidth = navExpanded ? shell.railExpanded : shell.railCollapsed

  const navigation = (temporary = false) => {
    const showText = navExpanded || temporary
    return <Box component="nav" aria-label="Primary navigation" className="app-rail" display="flex" flexDirection="column" height="100%" sx={{ overflow: 'hidden' }}>
      <Box className="rail-brand" display="flex" flexDirection="column" alignItems="stretch" gap={1.5}>
        {!temporary && <Tooltip title={navExpanded ? 'Collapse navigation' : 'Expand navigation'} placement="right">
          <Box display="flex" justifyContent={showText ? 'flex-end' : 'center'}>
            <IconButton
              size="small" onClick={() => setNavExpanded(value => !value)}
              aria-label={navExpanded ? 'Collapse navigation' : 'Expand navigation'}
              sx={{ color: 'var(--wcp-rail-muted)', '&:hover': { color: 'var(--wcp-rail-text)', bgcolor: 'var(--wcp-rail-hover)' } }}
            >
              <MenuRounded fontSize="small"/>
            </IconButton>
          </Box>
        </Tooltip>}
        <Box display="flex" justifyContent={showText ? 'flex-start' : 'center'}>
          {showText ? <Brand light compact/> : <Box role="img" aria-label={APP_NAME}><BrandIcon size={44}/></Box>}
        </Box>
      </Box>

      {showText && <Box className="rail-workspace">
        <Typography className="rail-workspace__label">Workspace</Typography>
        <Typography className="rail-workspace__name" title={user?.organization_name}>{user?.organization_name || 'No workspace'}</Typography>
      </Box>}

      <Box className="rail-scroll" sx={{ flex: 1, overflowY: 'auto', overflowX: 'hidden', py: .5 }}>
        <Box className="rail-nav">
          {showText && <Typography component="div" className="rail-section-label">Command</Typography>}
          {dashboardEntries.filter(entry => entry.show).map(entry => {
            const Icon = entry.icon
            const active = activeDashboard === entry.key
            return <Tooltip key={entry.key} title={!showText ? entry.label : ''} placement="right">
              <RouterLink to={entry.path} onClick={() => setMobileOpen(false)} className={`rail-item${active ? ' rail-item--active' : ''}`} aria-current={active ? 'page' : undefined} style={{ justifyContent: showText ? 'flex-start' : 'center', textDecoration: 'none' }}>
                <span className="rail-item__icon"><Icon sx={{ fontSize: 19 }}/></span>
                {showText && <span className="rail-item__label">{entry.label}</span>}
              </RouterLink>
            </Tooltip>
          })}

          {showText && <Typography component="div" className="rail-section-label">Work</Typography>}
          {modulesForUser.map(module => {
            const ModuleIcon = module.icon
            const active = currentModule?.label === module.label
            const open = openModules.includes(module.label)
            return <Box key={module.label} sx={{ mb: .25 }}>
              <Tooltip title={!showText ? module.label : ''} placement="right">
                <button
                  type="button"
                  className={`rail-item${active && !showText ? ' rail-item--active' : ''}${active ? ' rail-item--parent-active' : ''}`}
                  onClick={event => showText ? toggleModule(module.label) : setModuleAnchor({ el: event.currentTarget, module })}
                  aria-expanded={showText ? open : undefined}
                  aria-haspopup={!showText ? 'menu' : undefined}
                  style={{ justifyContent: showText ? 'flex-start' : 'center' }}
                >
                  <span className="rail-item__icon"><ModuleIcon sx={{ fontSize: 19 }}/></span>
                  {showText && <>
                    <span className="rail-item__label" style={{ color: active ? 'var(--wcp-rail-text)' : undefined }}>{module.label}</span>
                    <span className="rail-item__chevron">{open ? <KeyboardArrowDownRounded sx={{ fontSize: 17, transform: 'rotate(180deg)' }}/> : <KeyboardArrowDownRounded sx={{ fontSize: 17 }}/>}</span>
                  </>}
                </button>
              </Tooltip>
              {showText && open && <div className="rail-children" role="group" aria-label={`${module.label} pages`}>
                {module.items.map(item => {
                  const bestPath = module.items
                    .filter(candidate => location.pathname === candidate.path || location.pathname.startsWith(`${candidate.path}/`))
                    .sort((a, b) => b.path.length - a.path.length)[0]?.path
                  const selected = bestPath === item.path
                  return <RouterLink
                    key={item.path}
                    to={item.path}
                    onClick={() => setMobileOpen(false)}
                    className={`rail-child${selected ? ' rail-child--active' : ''}`}
                    aria-current={selected ? 'page' : undefined}
                  >
                    <span className="rail-child__dot" aria-hidden="true"/>
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.label}</span>
                  </RouterLink>
                })}
              </div>}
            </Box>
          })}
        </Box>
      </Box>

      <Box className="rail-footer">
        <Avatar sx={{ width: 30, height: 30, bgcolor: 'var(--wcp-rail-raised)', color: 'var(--wcp-rail-active-text)', fontSize: 10.5, fontWeight: 750, border: '1px solid var(--wcp-rail-line)' }}>{initials(user?.full_name)}</Avatar>
        {showText && <>
          <Box className="rail-footer__meta">
            <Typography className="rail-footer__name">{user?.full_name}</Typography>
            <Typography className="rail-footer__role">{user?.organization_name}</Typography>
          </Box>
          <Tooltip title="Sign out"><IconButton size="small" onClick={() => void logout()} aria-label="Sign out" sx={{ color: 'var(--wcp-rail-muted)', '&:hover': { color: 'var(--wcp-rail-text)', bgcolor: 'var(--wcp-rail-hover)' } }}><LogoutRounded sx={{ fontSize: 18 }}/></IconButton></Tooltip>
        </>}
      </Box>
    </Box>
  }

  return <Box className="app-shell" display="flex" sx={{ bgcolor: 'background.default' }}>
    <a className="skip-link" href="#main-content">Skip to main content</a>
    {desktop ? <Box component="aside" sx={{ width: navWidth, flex: '0 0 auto', transition: 'width 170ms cubic-bezier(0.2, 0, 0, 1)' }}>
      <Box sx={{ position: 'fixed', inset: '0 auto 0 0', width: navWidth, zIndex: 1200, transition: 'width 170ms cubic-bezier(0.2, 0, 0, 1)' }}>{navigation()}</Box>
    </Box> : <Drawer open={mobileOpen} onClose={() => setMobileOpen(false)} ModalProps={{ keepMounted: true }} PaperProps={{ sx: { width: 292, border: 0 } }}>{navigation(true)}</Drawer>}

    <Box display="flex" flexDirection="column" minWidth={0} flex={1}>
      <Box component="header" className={`app-topbar${scrolled ? ' app-topbar--scrolled' : ''}`} sx={{ position: 'sticky', top: 0, zIndex: 1100 }}>
        <Box display="flex" alignItems="center" gap={{ xs: 1, sm: 1.5 }} sx={{ minHeight: { xs: 54, sm: shell.topBar }, px: { xs: 1.5, sm: 2.5, lg: 3 } }}>
          {!desktop && <IconButton onClick={() => setMobileOpen(true)} aria-label="Open navigation" aria-expanded={mobileOpen}><MenuRounded/></IconButton>}
          <Box minWidth={0} sx={{ flex: 1 }}>
            <nav className="breadcrumb-trail" aria-label="Breadcrumb">
              <RouterLink to="/">
                <HomeOutlined sx={{ fontSize: 13 }}/>
                <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>WellSenseIQ</Box>
              </RouterLink>
              <span className="sep" aria-hidden="true">/</span>
              {dashboardLabel || !currentModule
                ? <span className="current" aria-current="page">{pageLabel}</span>
                : <>
                  <span>{sectionLabel}</span>
                  <span className="sep" aria-hidden="true">/</span>
                  <span className="current" aria-current="page">{pageLabel}</span>
                </>}
            </nav>
            <Typography sx={{ display: { xs: 'block', sm: 'none' }, fontSize: 12.5, fontWeight: 700, mt: .3 }} noWrap>{pageLabel}</Typography>
          </Box>
          <Box display="flex" alignItems="center" gap={{ xs: .5, sm: 1 }} ml="auto" sx={{ flex: '0 0 auto' }}>
            <Tooltip title="Search pages (Ctrl+K)">
              <Button
                size="small"
                variant="outlined"
                startIcon={<SearchRounded sx={{ fontSize: 17 }}/>}
                onClick={() => setCommandSearchOpen(true)}
                aria-label="Search pages"
                sx={{
                  minWidth: { xs: 34, sm: 190 },
                  px: { xs: .7, sm: 1.25 },
                  justifyContent: { xs: 'center', sm: 'flex-start' },
                  borderColor: 'divider',
                  color: 'text.secondary',
                  bgcolor: 'background.paper',
                  '& .MuiButton-startIcon': { mr: { xs: 0, sm: 1 } },
                }}
              >
                <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' }, flex: 1, textAlign: 'left', fontWeight: 500 }}>Search pages…</Box>
                <Box component="kbd" sx={{ display: { xs: 'none', md: 'inline-flex' }, ml: 1, px: .5, py: .1, border: '1px solid', borderColor: 'divider', borderRadius: .75, fontSize: 10.5, fontFamily: 'inherit' }}>Ctrl K</Box>
              </Button>
            </Tooltip>
            <NotificationBell/>
            <Tooltip title={mode === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}>
              <IconButton onClick={toggle} size="small" aria-label="Toggle color theme" sx={{ color: 'text.secondary' }}>{mode === 'light' ? <DarkModeOutlined sx={{ fontSize: 20 }}/> : <LightModeOutlined sx={{ fontSize: 20 }}/>}</IconButton>
            </Tooltip>
            <Box sx={{ width: '1px', height: 24, bgcolor: 'divider', mx: .5, display: { xs: 'none', sm: 'block' } }}/>
            <Tooltip title="Account menu">
              <button
                type="button"
                onClick={event => setAccountAnchor(event.currentTarget)}
                aria-label="Account menu"
                aria-haspopup="menu"
                aria-expanded={!!accountAnchor}
                className="rail-item"
                style={{ width: 'auto', color: 'var(--wcp-text)', background: 'transparent', padding: '4px 6px' }}
              >
                <Avatar sx={{ width: 30, height: 30, bgcolor: 'var(--wcp-accent-surface)', color: 'var(--wcp-accent-fg)', fontSize: 11.5, fontWeight: 750, border: '1px solid var(--wcp-accent-border)' }}>{initials(user?.full_name)}</Avatar>
                <Box sx={{ display: { xs: 'none', md: 'block' }, textAlign: 'left', lineHeight: 1.25 }}>
                  <Typography sx={{ fontSize: 12, fontWeight: 700, color: 'text.primary' }}>{user?.full_name}</Typography>
                  <Typography sx={{ fontSize: 10.5, color: 'text.secondary' }}>{user?.organization_name}</Typography>
                </Box>
                <KeyboardArrowDownRounded sx={{ color: 'text.secondary', fontSize: 17 }}/>
              </button>
            </Tooltip>
          </Box>
        </Box>
      </Box>

      <CommandSearch
        open={commandSearchOpen}
        destinations={searchableDestinations}
        onClose={() => setCommandSearchOpen(false)}
        onSelect={path => { setCommandSearchOpen(false); go(path) }}
      />
      <Menu anchorEl={moduleAnchor?.el} open={!!moduleAnchor} onClose={() => setModuleAnchor(null)}>
        {moduleAnchor?.module.items.map(item => <MenuItem key={item.path} selected={location.pathname === item.path} onClick={() => go(item.path)}>
          <item.icon sx={{ fontSize: 14.5, mr: 1.2, color: 'text.secondary' }}/>{item.label}
        </MenuItem>)}
      </Menu>
      <Menu anchorEl={accountAnchor} open={!!accountAnchor} onClose={() => setAccountAnchor(null)}>
        <Box sx={{ px: 2, py: 1.2, minWidth: 220 }}>
          <Typography fontSize={12.5} fontWeight={700}>{user?.full_name}</Typography>
          <Typography fontSize={11.5} color="text.secondary">{user?.email ?? user?.organization_name}</Typography>
        </Box>
        <Box sx={{ borderTop: '1px solid', borderColor: 'divider', my: .5 }}/>
        <MenuItem onClick={() => { setAccountAnchor(null); setPasswordDialog(true); setPasswordError('') }}>
          <ListItemIcon><VpnKeyOutlined sx={{ fontSize: 18 }}/></ListItemIcon>
          <ListItemText primaryTypographyProps={{ fontSize: 13.5 }}>Change password</ListItemText>
        </MenuItem>
        <MenuItem onClick={() => { setAccountAnchor(null); void logout() }}>
          <ListItemIcon><LogoutRounded sx={{ fontSize: 18 }}/></ListItemIcon>
          <ListItemText primaryTypographyProps={{ fontSize: 13.5 }}>Sign out</ListItemText>
        </MenuItem>
      </Menu>

      <Box component="main" id="main-content" tabIndex={-1} sx={{ flexGrow: 1, minWidth: 0, width: '100%', overflowX: 'clip', '&:focus': { outline: 'none' } }}>
        <Box
          className={`page-shell${location.pathname.startsWith('/operations') ? ' page-shell--ops-bleed' : ''}`}
          sx={
            location.pathname.startsWith('/operations')
              ? { p: 0 }
              : { px: { xs: 2, sm: 3, lg: 3 }, py: { xs: 2.25, sm: 3 } }
          }
        ><Outlet/></Box>
      </Box>
    </Box>

    <Snackbar open={!!apiNotice} onClose={() => setApiNotice(null)} anchorOrigin={{ vertical: 'top', horizontal: 'right' }} sx={{ mt: 7, maxWidth: 480 }}>
      <Alert severity={apiNotice && apiNotice.status === 403 ? 'warning' : 'error'} variant="filled" onClose={() => setApiNotice(null)}
        sx={{ width: '100%', boxShadow: 8, alignItems: 'center' }}>{apiNotice?.message}</Alert>
    </Snackbar>

    <FormDialog open={passwordDialog} title="Change your password" subtitle="You will be signed out of all sessions after updating." onClose={() => setPasswordDialog(false)} onSubmit={changePassword} busy={savingPassword} submitLabel="Update password">
      <Box display="grid" gap={2} pt={.5}>
        <TextField label="Current password" type="password" fullWidth autoComplete="current-password" value={currentPassword} onChange={event => setCurrentPassword(event.target.value)}/>
        <TextField label="New password" type="password" fullWidth autoComplete="new-password"
          helperText="12–128 characters, at least three of lowercase, uppercase, number and symbol. The last five passwords cannot be reused."
          value={newPassword} onChange={event => setNewPassword(event.target.value)}/>
        <ErrorMessage message={passwordError}/>
      </Box>
    </FormDialog>
  </Box>
}
