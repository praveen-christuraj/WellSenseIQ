/**
 * Module access — the one place that answers "may this account see this
 * family of pages, and which dashboard may it land on?".
 *
 * The API is the security boundary (every route is guarded with
 * `Depends(require(...))`); this module exists so the interface can hide what the
 * API would refuse and so a landing page is never a surprise. It deliberately
 * encodes **capability names, not role names**: a workspace may call its roles
 * anything, and a user may hold several.
 *
 * Two families are defined:
 *
 * * **Costing** — Rig & Well, AFE, Daily Cost, Invoice Processing, Costing sets,
 *   Templates, Cost Intelligence, costing reports.
 * * **Operations** — every `ops-*` page plus the shared well geometry it draws.
 *
 * `master-data`, `users`, `roles`, `audit` and the assistant belong to neither:
 * they are workspace capabilities that both teams may hold.
 */

export type ModuleFamily = 'costing' | 'operations'

/** Any one of these opens the costing dashboard and its pages. */
export const COSTING_READ = ['rig-well:read', 'afe:read', 'daily-cost:read'] as const
/** Any one of these opens the operations dashboard and its pages. */
export const OPERATIONS_READ = ['ops-dashboard:read', 'ops-report:read', 'ops-analytics:read'] as const

/** The dashboard capabilities. They grant no data on their own. */
export const DASHBOARD_COSTING = 'dashboard:costing'
export const DASHBOARD_OPERATIONS = 'dashboard:operations'
export const DASHBOARD_COMBINED = 'dashboard:combined'

/** Invoice-only roles have a real home that does not require a costing dashboard. */
export const INVOICE_DIGITAL_ACCESS = [
  'invoice-processing:prepare', 'invoice-processing:check',
  'invoice-processing:verify-approval', 'invoice-processing:approve-approval',
] as const

type Can = (permission: string) => boolean

export function canAny(can: Can, keys: readonly string[]): boolean {
  return keys.some(key => can(key))
}

/** The account may read the costing modules (so the costing dashboard has figures). */
export function canReadCosting(can: Can): boolean {
  return canAny(can, COSTING_READ)
}

/** The account may read the operations modules. */
export function canReadOperations(can: Can): boolean {
  return canAny(can, OPERATIONS_READ)
}

/**
 * The dashboard an account should land on.
 *
 * Order, and why:
 * 1. A dashboard capability is an *explicit grant* from an administrator, so it
 *    wins over inference. Both → Portfolio; one → that one.
 * 2. Otherwise the previous behaviour is preserved exactly: a costing reader
 *    lands on the Costing dashboard, then the operations fallback chain runs.
 *    A workspace that grants no dashboard capability therefore sees no change.
 */
export function landingRoute(can: Can): string {
  const costingDashboard = can(DASHBOARD_COSTING) && canReadCosting(can)
  const operationsDashboard = can(DASHBOARD_OPERATIONS) && canReadOperations(can)
  const combined = can(DASHBOARD_COMBINED)
  if (combined && (canReadCosting(can) || canReadOperations(can))) return '/combined-dashboard'
  if (costingDashboard && operationsDashboard) return '/combined-dashboard'
  if (costingDashboard) return '/business-dashboard'
  if (operationsDashboard) return '/operations-dashboard'
  return legacyLandingRoute(can)
}

/** The landing rule that shipped before the dashboards existed, unchanged. */
export function legacyLandingRoute(can: Can): string {
  if (canReadCosting(can)) return '/business-dashboard'
  if (can('ops-dashboard:read')) return '/operations'
  if (can('ops-plan:read')) return '/operations/plans'
  if (can('ops-report:read')) return '/operations/reports'
  if (can('ops-analytics:read')) return '/operations/analytics'
  if (can('ops-master:read')) return '/operations/library'
  if (can('ops-settings:read')) return '/operations/settings'
  if (can('ops-doc:read')) return '/operations/documents'
  if (canAny(can, INVOICE_DIGITAL_ACCESS)) return '/invoice-processing/approvals'
  if (can('invoice-processing:read')) return '/invoice-processing'
  if (can('invoice-processing:configure')) return '/invoice-processing/configuration'
  return can('users:read') ? '/users' : '/dashboard'
}

/**
 * Which dashboard links the rail should show.
 *
 * A costing reader keeps the Costing dashboard link it had before (the previous
 * rail showed it from `rig-well:read`). The Operations and Portfolio links appear
 * when the matching dashboard capability — or, for Portfolio, both families —
 * are held, so a page never appears that the account cannot open.
 */
export function dashboardLinks(can: Can): { costing: boolean; operations: boolean; combined: boolean } {
  const costingRead = canReadCosting(can)
  const operationsRead = canReadOperations(can)
  const costingDashboard = can(DASHBOARD_COSTING)
  const operationsDashboard = can(DASHBOARD_OPERATIONS)
  // Costing keeps exactly the rule it had: readable costing data means the link
  // appears, whether or not a `dashboard:costing` grant was handed out as well.
  const costing = costingRead
  // Operations follows the same shape — readable operations *dashboard data* opens
  // the page — so an operations team needs no extra grant to find it, and the
  // panels inside still each check their own capability.
  const operations = operationsRead && (operationsDashboard || can('ops-dashboard:read'))
  // Combined must be true in every case `landingRoute` can send somebody there,
  // otherwise the landing page has no rail entry and the reader cannot get back to
  // it. That is: an explicit combined grant over a readable family, or both
  // dashboards over both readable families (which is what rule 2 of the landing
  // order selects).
  const combined = (can(DASHBOARD_COMBINED) && (costingRead || operationsRead))
    || (costingDashboard && operationsDashboard && costingRead && operationsRead)
  return { costing, operations, combined }
}

// ---------------------------------------------------------------------------
// Bundle modules
//
// The Consolidated Well PDF Bundle mixes two families. Each module is listed only
// when its own capability is held, and the builder re-checks: a dialog is not a
// security boundary. The API would refuse the payload anyway, but refusing it
// *silently* used to leave an empty section in the file — the notice now says so.
// ---------------------------------------------------------------------------

export type BundleFamily = 'operations' | 'costing'

export const BUNDLE_FAMILY_LABEL: Record<BundleFamily, string> = {
  operations: 'Well Operations',
  costing: 'Costing',
}

/** Which capability each bundle module needs. Kept beside the module list itself. */
export const BUNDLE_MODULE_PERMISSION: Record<string, string> = {
  ops_summary: 'ops-report:read',
  ops_activity: 'ops-report:read',
  ops_sequence: 'ops-plan:read',
  ops_analytics: 'ops-analytics:read',
  afe: 'afe:read',
  daily_cost: 'daily-cost:read',
  drill_in: 'daily-cost:read',
  well_analysis: 'daily-cost:read',
  lih: 'daily-cost:read',
  ndt: 'daily-cost:read',
  mud: 'daily-cost:read',
}

export function bundleModuleAllowed(can: Can, key: string): boolean {
  const permission = BUNDLE_MODULE_PERMISSION[key]
  return !permission || can(permission)
}
