import { lazy, Suspense, type ReactNode } from 'react'
import { Box, CircularProgress } from '@mui/material'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './context/AuthContext'
import PasswordChangeGate from './components/PasswordChangeGate'
import { DASHBOARD_COMBINED, DASHBOARD_OPERATIONS, landingRoute } from './lib/moduleAccess'
import { DIGITAL_APPROVAL_PERMISSIONS } from './lib/invoiceProcessing'

const Layout = lazy(() => import('./components/Layout'))
const Login = lazy(() => import('./pages/Login'))
const Overview = lazy(() => import('./pages/Overview'))
const BusinessDashboard = lazy(() => import('./pages/BusinessDashboard'))
const OperationsDashboard = lazy(() => import('./pages/OperationsDashboard'))
const CombinedDashboard = lazy(() => import('./pages/CombinedDashboard'))
const Users = lazy(() => import('./pages/Users'))
const Roles = lazy(() => import('./pages/Roles'))
const Permissions = lazy(() => import('./pages/Permissions'))
const SecurityCenter = lazy(() => import('./pages/SecurityCenter'))
const Assignments = lazy(() => import('./pages/Assignments'))
const AuditLog = lazy(() => import('./pages/AuditLog'))
const OtherManagementOverview = lazy(() => import('./pages/OtherManagementOverview'))
const DatabaseBrowser = lazy(() => import('./pages/DatabaseBrowser'))
const DatabaseTableView = lazy(() => import('./pages/DatabaseTableView'))
const TaskManager = lazy(() => import('./pages/TaskManager'))
const Notifications = lazy(() => import('./pages/Notifications'))
const NotFound = lazy(() => import('./pages/NotFound'))
const MasterDataOverview = lazy(() => import('./pages/MasterDataOverview'))
const MasterDataRecords = lazy(() => import('./pages/MasterDataRecords'))
const DeletedMasterData = lazy(() => import('./pages/DeletedMasterData'))
const Vendors = lazy(() => import('./pages/Vendors'))
const Services = lazy(() => import('./pages/Services'))
const PoSoOrders = lazy(() => import('./pages/PoSoOrders'))
const Tangibles = lazy(() => import('./pages/Tangibles'))
const Consumables = lazy(() => import('./pages/Consumables'))
const CatalogueLists = lazy(() => import('./pages/CatalogueLists'))
const RigWellOverview = lazy(() => import('./pages/RigWellOverview'))
const Blocks = lazy(() => import('./pages/Blocks'))
const Rigs = lazy(() => import('./pages/Rigs'))
const Wells = lazy(() => import('./pages/Wells'))
const WellboreSettings = lazy(() => import('./pages/WellboreSettings'))
const WellSubActivities = lazy(() => import('./pages/WellSubActivities'))
const RigWellDeleted = lazy(() => import('./pages/RigWellDeleted'))
const AfeOverview = lazy(() => import('./pages/AfeOverview'))
const AfeManagement = lazy(() => import('./pages/AfeManagement'))
const AfeEstimate = lazy(() => import('./pages/AfeEstimate'))
const DailyCostManagement = lazy(() => import('./pages/DailyCostManagement'))
const DailyCostSheet = lazy(() => import('./pages/DailyCostSheet'))
const DailyCostAnalysis = lazy(() => import('./pages/DailyCostAnalysis'))
const DailyCostElapsedHours = lazy(() => import('./pages/DailyCostElapsedHours'))
const LihCostRegister = lazy(() => import('./pages/LihCostRegister'))
const FuelCostRegister = lazy(() => import('./pages/FuelCostRegister'))
const MudCostAnalysis = lazy(() => import('./pages/MudCostAnalysis'))
const CostReconciliation = lazy(() => import('./pages/CostReconciliation'))
const NdtInspectionRegister = lazy(() => import('./pages/NdtInspectionRegister'))
const InvoiceProcessingDashboard = lazy(() => import('./pages/InvoiceProcessingDashboard'))
const InvoiceRegister = lazy(() => import('./pages/InvoiceRegister'))
const InvoiceEditor = lazy(() => import('./pages/InvoiceEditor'))
const InvoiceDetail = lazy(() => import('./pages/InvoiceDetail'))
const InvoiceApprovals = lazy(() => import('./pages/InvoiceApprovals'))
const InvoiceConfiguration = lazy(() => import('./pages/InvoiceConfiguration'))
const InvoiceInbox = lazy(() => import('./pages/InvoiceInbox'))
const InvoiceUnifiedRegister = lazy(() => import('./pages/InvoiceUnifiedRegister'))
const InvoiceWorkspace = lazy(() => import('./pages/InvoiceWorkspace'))
const InvoiceWorkflowTracker = lazy(() => import('./pages/InvoiceWorkflowTracker'))
const InvoicePaymentRegister = lazy(() => import('./pages/InvoicePaymentRegister'))
const InvoiceEpicorReconciliation = lazy(() => import('./pages/InvoiceEpicorReconciliation'))
const InvoiceVendorStatements = lazy(() => import('./pages/InvoiceVendorStatements'))
const InvoiceAgeingAnalysis = lazy(() => import('./pages/InvoiceAgeingAnalysis'))
const InvoiceExceptions = lazy(() => import('./pages/InvoiceExceptions'))
const InvoiceReportsAnalytics = lazy(() => import('./pages/InvoiceReportsAnalytics'))
const CostingSets = lazy(() => import('./pages/CostingSets'))
const Templates = lazy(() => import('./pages/Templates'))
const Reports = lazy(() => import('./pages/Reports'))
const ReportBuilder = lazy(() => import('./pages/ReportBuilder'))
const ReportDesigner = lazy(() => import('./pages/ReportDesigner'))
const CustomReports = lazy(() => import('./pages/CustomReports'))
const CustomReportViewer = lazy(() => import('./pages/CustomReportViewer'))
const BackupRecovery = lazy(() => import('./pages/BackupRecovery'))
const WellCostComparisonReport = lazy(() => import('./pages/WellCostComparisonReport'))
const CasingPolicyComparisonReport = lazy(() => import('./pages/reports/CasingPolicyComparisonReport'))
const ConsumptionLossesReport = lazy(() => import('./pages/ConsumptionLossesReport'))
const MudChemicalsUsageReport = lazy(() => import('./pages/reports/MudChemicalsUsageReport'))
const DrillBitsUsageReport = lazy(() => import('./pages/reports/DrillBitsUsageReport'))
const TangiblesUsageReport = lazy(() => import('./pages/reports/TangiblesUsageReport'))
const ServiceWiseCostReport = lazy(() => import('./pages/reports/ServiceWiseCostReport'))
const VendorWiseCostReport = lazy(() => import('./pages/reports/VendorWiseCostReport'))
const NptUpaReport = lazy(() => import('./pages/reports/NptUpaReport'))
const Assistant = lazy(() => import('./pages/Assistant'))
const CommandCentre = lazy(() => import('./pages/operations/CommandCentre'))
const OperationsDocuments = lazy(() => import('./pages/operations/Documents'))
const OperationsReports = lazy(() => import('./pages/operations/Reports'))
const OperationsSummary = lazy(() => import('./pages/operations/Summary'))
const OperationsElapsedDays = lazy(() => import('./pages/operations/ElapsedDays'))
const OperationsGuide = lazy(() => import('./pages/operations/Guide'))
const OperationsAnalytics = lazy(() => import('./pages/operations/Analytics'))
const OperationsLibrary = lazy(() => import('./pages/operations/Library'))
const OperationsSettings = lazy(() => import('./pages/operations/Settings'))
const OperationsPlans = lazy(() => import('./pages/operations/Plans'))
const AssignSequencePage = lazy(() => import('./pages/operations/AssignSequencePage'))
const ReportImportPage = lazy(() => import('./pages/operations/ReportImportPage'))
const ReportReopenPage = lazy(() => import('./pages/operations/ReportReopenPage'))
const ExtractionReviewPage = lazy(() => import('./pages/operations/ExtractionReviewPage'))
const OperationsReportPage = lazy(() => import('./pages/operations/ReportPage'))
const ProgrammePage = lazy(() => import('./pages/operations/ProgrammePage'))
const CalculatorPage = lazy(() => import('./pages/operations/CalculatorPage'))
const OperationsWellPath = lazy(() => import('./pages/operations/WellPath'))
const CostIntelligence = lazy(() => import('./pages/CostIntelligence'))
const CustomDataOverview = lazy(() => import('./pages/CustomDataOverview'))
const CustomDataGrid = lazy(() => import('./pages/CustomDataGrid'))
const CustomDataDesigner = lazy(() => import('./pages/CustomDataDesigner'))
const CustomDataImportReview = lazy(() => import('./pages/CustomDataImportReview'))
const CustomDataImports = lazy(() => import('./pages/CustomDataImports'))
const CustomDataDeleted = lazy(() => import('./pages/CustomDataDeleted'))

/** The capabilities that make the combined view meaningful (it draws the costing half). */
const COSTING_ROUTE_PERMISSIONS = ['rig-well:read', 'afe:read', 'daily-cost:read']

// Every listed permission is required (AND).
function Guard({ permission, children }: { permission: string | string[]; children: ReactNode }) {
  const { can } = useAuth()
  const allowed = Array.isArray(permission) ? permission.every(can) : can(permission)
  return allowed ? children : <Navigate to="/" replace/>
}

// Landing after login. The order lives in `lib/moduleAccess` so that the rail,
// the guards and this redirect cannot disagree about who lands where:
//   * an explicit dashboard grant wins — Portfolio when both families are
//     readable or when `dashboard:combined` is held, otherwise the dashboard the
//     grant names;
//   * without a grant, the previous rule is preserved exactly (a costing reader
//     lands on the Business Dashboard, then the operations fallback chain runs),
//     so no workspace sees a changed home page just by upgrading.
function Landing() {
  const { can } = useAuth()
  return <Navigate to={landingRoute(can)} replace/>
}

// Any listed permission is enough (OR), used by the module overview.
function GuardAny({ permissions, children }: { permissions: string[]; children: ReactNode }) {
  const { can } = useAuth()
  return permissions.some(can) ? children : <Navigate to="/" replace/>
}

export default function App() {
  const { user, loading, mustChangePassword } = useAuth()
  if (loading) return <Box display="grid" sx={{ placeItems: 'center', minHeight: '100vh' }}><CircularProgress/></Box>
  // A security-centre action can demand a new password; until it is set the API
  // refuses every other route, so the gate replaces the whole workspace.
  if (user && mustChangePassword) return <PasswordChangeGate/>

  return <Suspense fallback={<Box display="grid" sx={{ placeItems: 'center', minHeight: '60vh' }}><CircularProgress/></Box>}>
    <Routes>
      {!user ? <>
        <Route path="/login" element={<Login/>}/>
        <Route path="*" element={<Navigate to="/login" replace/>}/>
      </> : <>
        <Route path="/login" element={<Navigate to="/" replace/>}/>
        <Route element={<Layout/>}>
          <Route index element={<Landing/>}/>
          <Route path="dashboard" element={<GuardAny permissions={['users:read', 'roles:read', 'permissions:read']}><Overview/></GuardAny>}/>
          <Route path="business-dashboard" element={<GuardAny permissions={['rig-well:read', 'afe:read', 'daily-cost:read']}><BusinessDashboard/></GuardAny>}/>
          {/* The three dashboards. Each one lists the *data* capabilities that
              make it meaningful plus its own dashboard capability, so a grant of
              `dashboard:operations` alone never opens a page that has no data to
              draw. The combined page opens for either family and shows the half
              the caller may read (see the page's own denied panels). */}
          <Route path="operations-dashboard" element={<GuardAny permissions={['dashboard:operations', 'ops-dashboard:read', 'ops-report:read', 'ops-analytics:read']}><OperationsDashboard/></GuardAny>}/>
          <Route path="combined-dashboard" element={<GuardAny permissions={[DASHBOARD_COMBINED, DASHBOARD_OPERATIONS, ...COSTING_ROUTE_PERMISSIONS]}><CombinedDashboard/></GuardAny>}/>
          <Route path="users" element={<Guard permission="users:read"><Users/></Guard>}/>
          <Route path="roles" element={<Guard permission="roles:read"><Roles/></Guard>}/>
          <Route path="permissions" element={<Guard permission="permissions:read"><Permissions/></Guard>}/>
          <Route path="assignments" element={<Guard permission={["assignments:write", "users:read", "roles:read", "permissions:read"]}><Assignments/></Guard>}/>
          <Route path="security" element={<GuardAny permissions={['security:read', 'security:password-reset', 'security:unlock']}><SecurityCenter/></GuardAny>}/>
          <Route path="audit" element={<Navigate to="/other-management/audit" replace/>}/>
          <Route path="other-management" element={<GuardAny permissions={['audit:read', 'database-browser:read', 'tasks:read', 'backup:read']}><OtherManagementOverview/></GuardAny>}/>
          <Route path="other-management/audit" element={<Guard permission="audit:read"><AuditLog/></Guard>}/>
          <Route path="other-management/database" element={<Guard permission="database-browser:read"><DatabaseBrowser/></Guard>}/>
          <Route path="other-management/backup" element={<GuardAny permissions={['backup:read', 'backup:create', 'backup:delete', 'backup:settings', 'backup:restore-request', 'backup:restore-approve', 'backup:restore-execute']}><BackupRecovery/></GuardAny>}/>
          <Route path="other-management/database/:tableName" element={<Guard permission="database-browser:read"><DatabaseTableView/></Guard>}/>
          <Route path="other-management/tasks" element={<Guard permission="tasks:read"><TaskManager/></Guard>}/>
          <Route path="other-management/notifications" element={<Notifications/>}/>
          <Route path="reports/cost-intelligence" element={<Guard permission="cost-intelligence:read"><CostIntelligence/></Guard>}/>
          <Route path="assistant" element={<Guard permission="assistant:read"><Assistant/></Guard>}/>
          <Route path="master-data" element={<Guard permission="master-data:read"><MasterDataOverview/></Guard>}/>
          <Route path="master-data/records" element={<Guard permission="master-data:read"><MasterDataRecords/></Guard>}/>
          <Route path="master-data/services" element={<Guard permission="master-data:read"><Services/></Guard>}/>
          <Route path="master-data/vendors" element={<Guard permission="master-data:read"><Vendors/></Guard>}/>
          <Route path="master-data/po-so-orders" element={<Guard permission="master-data:read"><PoSoOrders/></Guard>}/>
          <Route path="master-data/tangibles" element={<Guard permission="master-data:read"><Tangibles/></Guard>}/>
          <Route path="master-data/consumables" element={<Guard permission="master-data:read"><Consumables/></Guard>}/>
          <Route path="master-data/catalogue-lists" element={<Guard permission="master-data:read"><CatalogueLists/></Guard>}/>
          <Route path="master-data/deleted" element={<Guard permission="master-data:read"><DeletedMasterData/></Guard>}/>
          <Route path="rig-well" element={<Guard permission="rig-well:read"><RigWellOverview/></Guard>}/>
          <Route path="rig-well/blocks" element={<Guard permission="rig-well:read"><Blocks/></Guard>}/>
          <Route path="rig-well/rigs" element={<Guard permission="rig-well:read"><Rigs/></Guard>}/>
          <Route path="rig-well/wells" element={<Guard permission="rig-well:read"><Wells/></Guard>}/>
          <Route path="rig-well/wellbore-settings" element={<Guard permission="rig-well:read"><WellboreSettings/></Guard>}/>
          <Route path="rig-well/sub-activities" element={<Guard permission="rig-well:read"><WellSubActivities/></Guard>}/>
          <Route path="rig-well/deleted" element={<Guard permission="rig-well:read"><RigWellDeleted/></Guard>}/>
          <Route path="costing-sets" element={<Guard permission="costing-sets:read"><CostingSets/></Guard>}/>
          <Route path="record-templates" element={<Guard permission="template:read"><Templates/></Guard>}/>
          <Route path="afe" element={<Guard permission="afe:read"><AfeOverview/></Guard>}/>
          <Route path="afe/register" element={<Guard permission="afe:read"><AfeManagement/></Guard>}/>
          <Route path="afe/estimate/:afeId" element={<Guard permission="afe:read"><AfeEstimate/></Guard>}/>
          <Route path="daily-cost" element={<Guard permission="daily-cost:read"><DailyCostManagement/></Guard>}/>
          <Route path="daily-cost/entries/:entryId" element={<Guard permission="daily-cost:read"><DailyCostSheet/></Guard>}/>
          <Route path="daily-cost/mud-cost-analysis" element={<Guard permission="daily-cost:read"><MudCostAnalysis/></Guard>}/>
          <Route path="daily-cost/reconciliation" element={<Guard permission="daily-cost:read"><CostReconciliation/></Guard>}/>
          <Route path="daily-cost/lih-register" element={<Guard permission="daily-cost:read"><LihCostRegister/></Guard>}/>
          <Route path="daily-cost/fuel-cost-register" element={<Guard permission="daily-cost:read"><FuelCostRegister/></Guard>}/>
          <Route path="daily-cost/ndt-inspections" element={<Guard permission="daily-cost:read"><NdtInspectionRegister/></Guard>}/>
          <Route path="daily-cost/elapsed-hours" element={<Guard permission="daily-cost:read"><DailyCostElapsedHours/></Guard>}/>
          <Route path="daily-cost/analysis" element={<Guard permission="daily-cost:read"><DailyCostAnalysis/></Guard>}/>
          <Route path="daily-cost/analysis/:wellId" element={<Guard permission="daily-cost:read"><DailyCostAnalysis/></Guard>}/>
          <Route path="invoice-processing" element={<Guard permission="invoice-processing:read"><InvoiceProcessingDashboard/></Guard>}/>
          <Route path="invoice-processing/inbox" element={<Guard permission="invoice-processing:read"><InvoiceInbox/></Guard>}/>
          <Route path="invoice-processing/all-invoices" element={<Guard permission="invoice-processing:read"><InvoiceUnifiedRegister/></Guard>}/>
          <Route path="invoice-processing/canonical/:id" element={<Guard permission="invoice-processing:read"><InvoiceWorkspace/></Guard>}/>
          <Route path="invoice-processing/workflow-tracker" element={<Guard permission="invoice-processing:read"><InvoiceWorkflowTracker/></Guard>}/>
          <Route path="invoice-processing/payments" element={<Guard permission="invoice-processing:read"><InvoicePaymentRegister/></Guard>}/>
          <Route path="invoice-processing/reconciliation" element={<Guard permission="invoice-processing:read"><InvoiceEpicorReconciliation/></Guard>}/>
          <Route path="invoice-processing/statements" element={<Guard permission="invoice-processing:read"><InvoiceVendorStatements/></Guard>}/>
          <Route path="invoice-processing/ageing" element={<Guard permission="invoice-processing:read"><InvoiceAgeingAnalysis/></Guard>}/>
          <Route path="invoice-processing/exceptions" element={<Guard permission="invoice-processing:read"><InvoiceExceptions/></Guard>}/>
          <Route path="invoice-processing/reports" element={<Guard permission="invoice-processing:read"><InvoiceReportsAnalytics/></Guard>}/>
          <Route path="invoice-processing/register" element={<Guard permission="invoice-processing:read"><InvoiceRegister/></Guard>}/>
          <Route path="invoice-processing/deleted" element={<Guard permission="invoice-processing:read"><InvoiceRegister deletedView/></Guard>}/>
          <Route path="invoice-processing/configuration" element={<Guard permission="invoice-processing:configure"><InvoiceConfiguration/></Guard>}/>
          <Route path="invoice-processing/approvals" element={<GuardAny permissions={[...DIGITAL_APPROVAL_PERMISSIONS]}><InvoiceApprovals/></GuardAny>}/>
          <Route path="invoice-processing/idvs/new" element={<Guard permission="invoice-processing:create"><InvoiceEditor/></Guard>}/>
          <Route path="invoice-processing/idvs/:id/view" element={<GuardAny permissions={['invoice-processing:read', 'invoice-processing:configure', ...DIGITAL_APPROVAL_PERMISSIONS]}><InvoiceDetail/></GuardAny>}/>
          <Route path="invoice-processing/idvs/:id" element={<Guard permission="invoice-processing:update"><InvoiceEditor/></Guard>}/>
          <Route path="backdated" element={<Guard permission="custom-data:read"><CustomDataOverview/></Guard>}/>
          <Route path="backdated/datasets/:datasetId" element={<Guard permission="custom-data:read"><CustomDataGrid/></Guard>}/>
          <Route path="backdated/datasets/:datasetId/design" element={<Guard permission="custom-data:update"><CustomDataDesigner/></Guard>}/>
          <Route path="backdated/datasets/:datasetId/import" element={<Guard permission="custom-data:import"><CustomDataImportReview/></Guard>}/>
          <Route path="backdated/datasets/:datasetId/imports" element={<Guard permission="custom-data:import"><CustomDataImports/></Guard>}/>
          <Route path="backdated/datasets/:datasetId/deleted" element={<Guard permission="custom-data:delete"><CustomDataDeleted/></Guard>}/>
          <Route path="reports" element={<GuardAny permissions={['rig-well:read', 'afe:read', 'daily-cost:read', 'report-builder:read', 'custom-reports:read']}><Reports/></GuardAny>}/>
          <Route path="reports/builder" element={<GuardAny permissions={['report-builder:read', 'report-builder:create', 'report-builder:update']}><ReportBuilder/></GuardAny>}/>
          <Route path="reports/builder/:reportId" element={<GuardAny permissions={['report-builder:read', 'report-builder:create', 'report-builder:update']}><ReportDesigner/></GuardAny>}/>
          <Route path="reports/custom" element={<Guard permission="custom-reports:read"><CustomReports/></Guard>}/>
          <Route path="reports/custom/:reportId" element={<Guard permission="custom-reports:read"><CustomReportViewer/></Guard>}/>
          <Route path="reports/custom-report/:reportId" element={<Guard permission="custom-reports:read"><CustomReportViewer/></Guard>}/>
          <Route path="reports/well-cost-comparison" element={<Guard permission="rig-well:read"><GuardAny permissions={['afe:read', 'daily-cost:read']}><WellCostComparisonReport/></GuardAny></Guard>}/>
          <Route path="reports/casing-policy-comparison" element={<Guard permission="rig-well:read"><GuardAny permissions={['afe:read', 'daily-cost:read']}><CasingPolicyComparisonReport/></GuardAny></Guard>}/>
          <Route path="reports/consumption-losses" element={<Guard permission="daily-cost:read"><ConsumptionLossesReport/></Guard>}/>
          <Route path="reports/mud-chemicals-usage" element={<Guard permission="daily-cost:read"><MudChemicalsUsageReport/></Guard>}/>
          <Route path="reports/drill-bits-usage" element={<Guard permission="daily-cost:read"><DrillBitsUsageReport/></Guard>}/>
          <Route path="reports/tangibles-usage" element={<Guard permission="daily-cost:read"><TangiblesUsageReport/></Guard>}/>
          <Route path="reports/service-wise-cost" element={<Guard permission="daily-cost:read"><ServiceWiseCostReport/></Guard>}/>
          <Route path="reports/vendor-wise-cost" element={<Guard permission="daily-cost:read"><VendorWiseCostReport/></Guard>}/>
          <Route path="reports/npt-upa" element={<Guard permission="daily-cost:read"><NptUpaReport/></Guard>}/>
          <Route path="operations" element={<Guard permission="ops-dashboard:read"><CommandCentre/></Guard>}/>
          <Route path="operations/documents" element={<Guard permission="ops-doc:read"><OperationsDocuments/></Guard>}/>
          <Route path="operations/reports" element={<Guard permission="ops-report:read"><OperationsReports/></Guard>}/>
          <Route path="operations/reports/import" element={<Guard permission="ops-report:import"><ReportImportPage/></Guard>}/>
          <Route path="operations/reports/:id/reopen" element={<Guard permission="ops-report:reopen"><ReportReopenPage/></Guard>}/>
          <Route path="operations/reports/:id/review" element={<Guard permission="ops-report:read"><ExtractionReviewPage/></Guard>}/>
          <Route path="operations/reports/:id" element={<Guard permission="ops-report:read"><OperationsReportPage/></Guard>}/>
          <Route path="operations/elapsed-days" element={<Guard permission="ops-report:read"><OperationsElapsedDays/></Guard>}/>
          <Route path="operations/summary" element={<Guard permission="ops-report:read"><OperationsSummary/></Guard>}/>
          <Route path="operations/guide" element={<GuardAny permissions={['ops-report:read', 'ops-plan:read', 'ops-doc:read', 'ops-master:read']}><OperationsGuide/></GuardAny>}/>
          <Route path="operations/analytics" element={<Guard permission="ops-analytics:read"><OperationsAnalytics/></Guard>}/>
          <Route path="operations/calculation" element={<Guard permission="ops-dashboard:read"><CalculatorPage/></Guard>}/>
          <Route path="operations/library" element={<Guard permission="ops-master:read"><OperationsLibrary/></Guard>}/>
          <Route path="operations/settings" element={<Guard permission="ops-settings:read"><OperationsSettings/></Guard>}/>
          <Route path="operations/plans" element={<Guard permission="ops-plan:read"><OperationsPlans/></Guard>}/>
          <Route path="operations/plans/:id" element={<Guard permission="ops-plan:read"><ProgrammePage/></Guard>}/>
          <Route path="operations/reports/:id/assign" element={<Guard permission="ops-report:update"><AssignSequencePage/></Guard>}/>
          <Route path="operations/well-path" element={<GuardAny permissions={['ops-dashboard:read', 'ops-report:read', 'ops-analytics:read']}><OperationsWellPath/></GuardAny>}/>
          {/* An unknown address says so, and offers the way back, instead of
              silently pretending the user asked for the landing page. */}
          <Route path="*" element={<NotFound/>}/>
        </Route>
      </>}
    </Routes>
  </Suspense>
}
