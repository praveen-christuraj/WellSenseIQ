/// Typed mirror of `backend/app/schemas/business_dashboard.py`.
///
/// Money and duration values are kept exactly as the API serialised them (a
/// decimal string or a number) and are **never** recomputed here. The web client
/// does the same (`frontend/src/lib/businessDashboard.ts`). Formatting happens at
/// the edge, in `core/format/money_format.dart`.
library;

import '../../../core/json/json_read.dart';
import '../../../core/time/iso_date.dart';

String? _money(JsonMap json, String key) => readStringOrNull(json, key);

class DashboardCapabilities {
  const DashboardCapabilities({required this.plan, required this.budget, required this.actuals});

  final bool plan;
  final bool budget;
  final bool actuals;

  factory DashboardCapabilities.fromJson(JsonMap json) => DashboardCapabilities(
        plan: readBool(json, 'plan'),
        budget: readBool(json, 'budget'),
        actuals: readBool(json, 'actuals'),
      );

  static const DashboardCapabilities none =
      DashboardCapabilities(plan: false, budget: false, actuals: false);

  bool get any => plan || budget || actuals;
}

class RigOption {
  const RigOption({required this.id, required this.code, required this.name});

  final String id;
  final String code;
  final String name;

  factory RigOption.fromJson(JsonMap json) => RigOption(
        id: readString(json, 'id'),
        code: readString(json, 'code'),
        name: readString(json, 'name'),
      );

  String get label => name.isEmpty ? code : '$code \u00b7 $name';
}

class WellOption {
  const WellOption({
    required this.id,
    required this.code,
    required this.name,
    required this.rigId,
    required this.rigCode,
    required this.status,
  });

  final String id;
  final String code;
  final String name;
  final String rigId;
  final String rigCode;
  final String status;

  factory WellOption.fromJson(JsonMap json) => WellOption(
        id: readString(json, 'id'),
        code: readString(json, 'code'),
        name: readString(json, 'name'),
        rigId: readString(json, 'rig_id'),
        rigCode: readString(json, 'rig_code'),
        status: readString(json, 'status'),
      );
}

class AfeOption {
  const AfeOption({
    required this.id,
    required this.code,
    required this.name,
    required this.wellId,
    required this.rigId,
    required this.afeType,
    required this.status,
    required this.currency,
  });

  final String id;
  final String code;
  final String name;
  final String wellId;
  final String rigId;
  final String afeType;
  final String status;
  final String currency;

  factory AfeOption.fromJson(JsonMap json) => AfeOption(
        id: readString(json, 'id'),
        code: readString(json, 'code'),
        name: readString(json, 'name'),
        wellId: readString(json, 'well_id'),
        rigId: readString(json, 'rig_id'),
        afeType: readString(json, 'afe_type'),
        status: readString(json, 'status'),
        currency: readString(json, 'currency'),
      );
}

class DashboardFilterOptions {
  const DashboardFilterOptions({
    required this.rigs,
    required this.wells,
    required this.afes,
    required this.currencies,
    required this.defaultCurrency,
    required this.afeTypes,
  });

  final List<RigOption> rigs;
  final List<WellOption> wells;
  final List<AfeOption> afes;
  final List<String> currencies;
  final String defaultCurrency;
  final List<String> afeTypes;

  static const DashboardFilterOptions empty = DashboardFilterOptions(
    rigs: <RigOption>[],
    wells: <WellOption>[],
    afes: <AfeOption>[],
    currencies: <String>[],
    defaultCurrency: '',
    afeTypes: <String>[],
  );

  factory DashboardFilterOptions.fromJson(JsonMap json) => DashboardFilterOptions(
        rigs: readList<JsonMap>(json, 'rigs', (JsonMap item) => item)
            .map(RigOption.fromJson)
            .toList(growable: false),
        wells: readList<JsonMap>(json, 'wells', (JsonMap item) => item)
            .map(WellOption.fromJson)
            .toList(growable: false),
        afes: readList<JsonMap>(json, 'afes', (JsonMap item) => item)
            .map(AfeOption.fromJson)
            .toList(growable: false),
        currencies: readStringList(json, 'currencies'),
        defaultCurrency: readString(json, 'default_currency'),
        afeTypes: readStringList(json, 'afe_types'),
      );
}

/// Portfolio KPIs. Every value is nullable: null means "not available or not
/// permitted", which the UI renders as an em dash, never as zero.
class DashboardKpis {
  const DashboardKpis({
    this.rigs,
    this.wells,
    this.activeWells,
    this.completedWells,
    this.configuredWells,
    this.draftWells,
    this.afes,
    this.wellsWithActuals,
    this.plannedDays,
    this.actualDays,
    this.actualDaysBasis = '',
    this.recordedDays,
    this.nptDays,
    this.upaDays,
    this.dayVariance,
    this.afeAmount,
    this.sowAdjustedAmount,
    this.effectiveAfeAmount,
    this.actualAmount,
    this.rawActualAmount,
    this.reconciledAmount,
    this.totalReconciliationAdjustment,
    this.hasAnyReconciliation = false,
    this.hasCostReconciliation = false,
    this.afeBalance,
    this.utilisationPercent,
    this.nptAmount,
    this.upaAmount,
    this.otherExpensesAmount,
    this.plannedDepth,
    this.actualDepth,
    this.depthProgressPercent,
    this.depthUnit = '',
    this.overBudgetWells = 0,
    this.overBudgetAfes = 0,
    this.conversionPendingAfes = 0,
  });

  final int? rigs;
  final int? wells;
  final int? activeWells;
  final int? completedWells;
  final int? configuredWells;
  final int? draftWells;
  final int? afes;
  final int? wellsWithActuals;
  final String? plannedDays;
  final String? actualDays;
  final String actualDaysBasis;
  final int? recordedDays;
  final String? nptDays;
  final String? upaDays;
  final String? dayVariance;
  final String? afeAmount;
  final String? sowAdjustedAmount;
  final String? effectiveAfeAmount;
  final String? actualAmount;
  final String? rawActualAmount;
  final String? reconciledAmount;
  final String? totalReconciliationAdjustment;
  final bool hasAnyReconciliation;
  final bool hasCostReconciliation;
  final String? afeBalance;
  final String? utilisationPercent;
  final String? nptAmount;
  final String? upaAmount;
  final String? otherExpensesAmount;
  final String? plannedDepth;
  final String? actualDepth;
  final String? depthProgressPercent;
  final String depthUnit;
  final int overBudgetWells;
  final int overBudgetAfes;
  final int conversionPendingAfes;

  static const DashboardKpis empty = DashboardKpis();

  factory DashboardKpis.fromJson(JsonMap json) => DashboardKpis(
        rigs: readInt(json, 'rigs'),
        wells: readInt(json, 'wells'),
        activeWells: readInt(json, 'active_wells'),
        completedWells: readInt(json, 'completed_wells'),
        configuredWells: readInt(json, 'configured_wells'),
        draftWells: readInt(json, 'draft_wells'),
        afes: readInt(json, 'afes'),
        wellsWithActuals: readInt(json, 'wells_with_actuals'),
        plannedDays: _money(json, 'planned_days'),
        actualDays: _money(json, 'actual_days'),
        actualDaysBasis: readString(json, 'actual_days_basis'),
        recordedDays: readInt(json, 'recorded_days'),
        nptDays: _money(json, 'npt_days'),
        upaDays: _money(json, 'upa_days'),
        dayVariance: _money(json, 'day_variance'),
        afeAmount: _money(json, 'afe_amount'),
        sowAdjustedAmount: _money(json, 'sow_adjusted_amount'),
        effectiveAfeAmount: _money(json, 'effective_afe_amount'),
        actualAmount: _money(json, 'actual_amount'),
        rawActualAmount: _money(json, 'raw_actual_amount'),
        reconciledAmount: _money(json, 'reconciled_amount'),
        totalReconciliationAdjustment: _money(json, 'total_reconciliation_adjustment'),
        hasAnyReconciliation: readBool(json, 'has_any_reconciliation'),
        hasCostReconciliation: readBool(json, 'has_cost_reconciliation'),
        afeBalance: _money(json, 'afe_balance'),
        utilisationPercent: _money(json, 'utilisation_percent'),
        nptAmount: _money(json, 'npt_amount'),
        upaAmount: _money(json, 'upa_amount'),
        otherExpensesAmount: _money(json, 'other_expenses_amount'),
        plannedDepth: _money(json, 'planned_depth'),
        actualDepth: _money(json, 'actual_depth'),
        depthProgressPercent: _money(json, 'depth_progress_percent'),
        depthUnit: readString(json, 'depth_unit'),
        overBudgetWells: readInt(json, 'over_budget_wells') ?? 0,
        overBudgetAfes: readInt(json, 'over_budget_afes') ?? 0,
        conversionPendingAfes: readInt(json, 'conversion_pending_afes') ?? 0,
      );
}

class DashboardWellRow {
  const DashboardWellRow({
    required this.wellId,
    required this.wellCode,
    required this.wellName,
    this.wellLocation = '',
    this.block = '',
    this.status = '',
    this.configStatus = '',
    this.depthUnit = 'm',
    required this.rigId,
    required this.rigCode,
    required this.rigName,
    this.drillingPlannedDays,
    this.completionPlannedDays,
    this.plannedDays,
    this.sectionCount,
    this.plannedDepth,
    this.actualDepth,
    this.depthProgressPercent,
    this.afeCount,
    this.afeAmount,
    this.sowAdjustedAmount,
    this.effectiveAfeAmount,
    this.afeBalance,
    this.utilisationPercent,
    this.overBudget = false,
    this.actualAmount,
    this.rawActualAmount,
    this.reconciledAmount,
    this.totalReconciliationAdjustment,
    this.hasAnyReconciliation = false,
    this.servicesAmount,
    this.consumablesAmount,
    this.nptAmount,
    this.upaAmount,
    this.firstCostDate,
    this.lastCostDate,
    this.actualDays,
    this.actualDaysBasis = '',
    this.recordedDays,
    this.sheets,
    this.draftSheets,
    this.nptDays,
    this.upaDays,
    this.currency = '',
  });

  final String wellId;
  final String wellCode;
  final String wellName;
  final String wellLocation;
  final String block;
  final String status;
  final String configStatus;
  final String depthUnit;
  final String rigId;
  final String rigCode;
  final String rigName;
  final String? drillingPlannedDays;
  final String? completionPlannedDays;
  final String? plannedDays;
  final int? sectionCount;
  final String? plannedDepth;
  final String? actualDepth;
  final String? depthProgressPercent;
  final int? afeCount;
  final String? afeAmount;
  final String? sowAdjustedAmount;
  final String? effectiveAfeAmount;
  final String? afeBalance;
  final String? utilisationPercent;
  final bool overBudget;
  final String? actualAmount;
  final String? rawActualAmount;
  final String? reconciledAmount;
  final String? totalReconciliationAdjustment;
  final bool hasAnyReconciliation;
  final String? servicesAmount;
  final String? consumablesAmount;
  final String? nptAmount;
  final String? upaAmount;
  final IsoDate? firstCostDate;
  final IsoDate? lastCostDate;
  final String? actualDays;
  final String actualDaysBasis;
  final int? recordedDays;
  final int? sheets;
  final int? draftSheets;
  final String? nptDays;
  final String? upaDays;
  final String currency;

  factory DashboardWellRow.fromJson(JsonMap json) => DashboardWellRow(
        wellId: readString(json, 'well_id'),
        wellCode: readString(json, 'well_code'),
        wellName: readString(json, 'well_name'),
        wellLocation: readString(json, 'well_location'),
        block: readString(json, 'block'),
        status: readString(json, 'status'),
        configStatus: readString(json, 'config_status'),
        depthUnit: readString(json, 'depth_unit', fallback: 'm'),
        rigId: readString(json, 'rig_id'),
        rigCode: readString(json, 'rig_code'),
        rigName: readString(json, 'rig_name'),
        drillingPlannedDays: _money(json, 'drilling_planned_days'),
        completionPlannedDays: _money(json, 'completion_planned_days'),
        plannedDays: _money(json, 'planned_days'),
        sectionCount: readInt(json, 'section_count'),
        plannedDepth: _money(json, 'planned_depth'),
        actualDepth: _money(json, 'actual_depth'),
        depthProgressPercent: _money(json, 'depth_progress_percent'),
        afeCount: readInt(json, 'afe_count'),
        afeAmount: _money(json, 'afe_amount'),
        sowAdjustedAmount: _money(json, 'sow_adjusted_amount'),
        effectiveAfeAmount: _money(json, 'effective_afe_amount'),
        afeBalance: _money(json, 'afe_balance'),
        utilisationPercent: _money(json, 'utilisation_percent'),
        overBudget: readBool(json, 'over_budget'),
        actualAmount: _money(json, 'actual_amount'),
        rawActualAmount: _money(json, 'raw_actual_amount'),
        reconciledAmount: _money(json, 'reconciled_amount'),
        totalReconciliationAdjustment: _money(json, 'total_reconciliation_adjustment'),
        hasAnyReconciliation: readBool(json, 'has_any_reconciliation'),
        servicesAmount: _money(json, 'services_amount'),
        consumablesAmount: _money(json, 'consumables_amount'),
        nptAmount: _money(json, 'npt_amount'),
        upaAmount: _money(json, 'upa_amount'),
        firstCostDate: IsoDate.tryParse(json['first_cost_date']),
        lastCostDate: IsoDate.tryParse(json['last_cost_date']),
        actualDays: _money(json, 'actual_days'),
        actualDaysBasis: readString(json, 'actual_days_basis'),
        recordedDays: readInt(json, 'recorded_days'),
        sheets: readInt(json, 'sheets'),
        draftSheets: readInt(json, 'draft_sheets'),
        nptDays: _money(json, 'npt_days'),
        upaDays: _money(json, 'upa_days'),
        currency: readString(json, 'currency'),
      );

  String get displayName => wellName.isEmpty ? wellCode : '$wellCode \u00b7 $wellName';
}

class DashboardAfeRow {
  const DashboardAfeRow({
    required this.afeId,
    required this.afeCode,
    required this.afeName,
    this.afeType = '',
    this.configurationScope = '',
    this.status = '',
    this.wellId = '',
    this.wellCode = '',
    this.wellName = '',
    this.rigCode = '',
    this.currency = '',
    this.afeAmount,
    this.sowAdjustedAmount,
    this.hasSowAdjustment = false,
    this.sowRevision,
    this.effectiveAfeAmount,
    this.actualAmount,
    this.rawActualAmount,
    this.reconciledAmount,
    this.totalReconciliationAdjustment,
    this.hasAnyReconciliation = false,
    this.afeBalance,
    this.utilisationPercent,
    this.overBudget = false,
    this.conversionPending = false,
    this.firstCostDate,
    this.lastCostDate,
    this.actualDays,
    this.actualDaysBasis = '',
    this.recordedDays,
    this.sheets,
    this.nptDays,
    this.upaDays,
    this.nptAmount,
    this.upaAmount,
  });

  final String afeId;
  final String afeCode;
  final String afeName;
  final String afeType;
  final String configurationScope;
  final String status;
  final String wellId;
  final String wellCode;
  final String wellName;
  final String rigCode;
  final String currency;
  final String? afeAmount;
  final String? sowAdjustedAmount;
  final bool hasSowAdjustment;
  final int? sowRevision;
  final String? effectiveAfeAmount;
  final String? actualAmount;
  final String? rawActualAmount;
  final String? reconciledAmount;
  final String? totalReconciliationAdjustment;
  final bool hasAnyReconciliation;
  final String? afeBalance;
  final String? utilisationPercent;
  final bool overBudget;
  final bool conversionPending;
  final IsoDate? firstCostDate;
  final IsoDate? lastCostDate;
  final String? actualDays;
  final String actualDaysBasis;
  final int? recordedDays;
  final int? sheets;
  final String? nptDays;
  final String? upaDays;
  final String? nptAmount;
  final String? upaAmount;

  factory DashboardAfeRow.fromJson(JsonMap json) => DashboardAfeRow(
        afeId: readString(json, 'afe_id'),
        afeCode: readString(json, 'afe_code'),
        afeName: readString(json, 'afe_name'),
        afeType: readString(json, 'afe_type'),
        configurationScope: readString(json, 'configuration_scope'),
        status: readString(json, 'status'),
        wellId: readString(json, 'well_id'),
        wellCode: readString(json, 'well_code'),
        wellName: readString(json, 'well_name'),
        rigCode: readString(json, 'rig_code'),
        currency: readString(json, 'currency'),
        afeAmount: _money(json, 'afe_amount'),
        sowAdjustedAmount: _money(json, 'sow_adjusted_amount'),
        hasSowAdjustment: readBool(json, 'has_sow_adjustment'),
        sowRevision: readInt(json, 'sow_revision'),
        effectiveAfeAmount: _money(json, 'effective_afe_amount'),
        actualAmount: _money(json, 'actual_amount'),
        rawActualAmount: _money(json, 'raw_actual_amount'),
        reconciledAmount: _money(json, 'reconciled_amount'),
        totalReconciliationAdjustment: _money(json, 'total_reconciliation_adjustment'),
        hasAnyReconciliation: readBool(json, 'has_any_reconciliation'),
        afeBalance: _money(json, 'afe_balance'),
        utilisationPercent: _money(json, 'utilisation_percent'),
        overBudget: readBool(json, 'over_budget'),
        conversionPending: readBool(json, 'conversion_pending'),
        firstCostDate: IsoDate.tryParse(json['first_cost_date']),
        lastCostDate: IsoDate.tryParse(json['last_cost_date']),
        actualDays: _money(json, 'actual_days'),
        actualDaysBasis: readString(json, 'actual_days_basis'),
        recordedDays: readInt(json, 'recorded_days'),
        sheets: readInt(json, 'sheets'),
        nptDays: _money(json, 'npt_days'),
        upaDays: _money(json, 'upa_days'),
        nptAmount: _money(json, 'npt_amount'),
        upaAmount: _money(json, 'upa_amount'),
      );
}

class DashboardRigRow {
  const DashboardRigRow({
    required this.rigId,
    required this.rigCode,
    required this.rigName,
    required this.wells,
    this.activeWells = 0,
    this.completedWells = 0,
    this.plannedDays,
    this.actualDays,
    this.nptDays,
    this.upaDays,
    this.afeAmount,
    this.effectiveAfeAmount,
    this.actualAmount,
    this.rawActualAmount,
    this.reconciledAmount,
    this.afeBalance,
    this.plannedDepth,
    this.actualDepth,
    this.draftSheets,
  });

  final String rigId;
  final String rigCode;
  final String rigName;
  final int wells;
  final int activeWells;
  final int completedWells;
  final String? plannedDays;
  final String? actualDays;
  final String? nptDays;
  final String? upaDays;
  final String? afeAmount;
  final String? effectiveAfeAmount;
  final String? actualAmount;
  final String? rawActualAmount;
  final String? reconciledAmount;
  final String? afeBalance;
  final String? plannedDepth;
  final String? actualDepth;
  final int? draftSheets;

  String get label => rigName.isEmpty ? rigCode : '$rigCode \u00b7 $rigName';

  factory DashboardRigRow.fromJson(JsonMap json) => DashboardRigRow(
        rigId: readString(json, 'rig_id'),
        rigCode: readString(json, 'rig_code'),
        rigName: readString(json, 'rig_name'),
        wells: readInt(json, 'wells') ?? 0,
        activeWells: readInt(json, 'active_wells') ?? 0,
        completedWells: readInt(json, 'completed_wells') ?? 0,
        plannedDays: _money(json, 'planned_days'),
        actualDays: _money(json, 'actual_days'),
        nptDays: _money(json, 'npt_days'),
        upaDays: _money(json, 'upa_days'),
        afeAmount: _money(json, 'afe_amount'),
        effectiveAfeAmount: _money(json, 'effective_afe_amount'),
        actualAmount: _money(json, 'actual_amount'),
        rawActualAmount: _money(json, 'raw_actual_amount'),
        reconciledAmount: _money(json, 'reconciled_amount'),
        afeBalance: _money(json, 'afe_balance'),
        plannedDepth: _money(json, 'planned_depth'),
        actualDepth: _money(json, 'actual_depth'),
        draftSheets: readInt(json, 'draft_sheets'),
      );
}

class DashboardDailyPoint {
  const DashboardDailyPoint({
    required this.costDate,
    required this.actual,
    this.rawActual,
    this.reconciliationAdjustment,
    required this.cumulative,
    this.npt,
    this.upa,
    this.tangibles,
    this.operational,
    this.services,
    this.consumables,
    this.otherExpenses,
    this.sheets = 0,
  });

  final IsoDate costDate;
  final String actual;
  final String? rawActual;
  final String? reconciliationAdjustment;
  final String cumulative;
  final String? npt;
  final String? upa;
  final String? tangibles;
  final String? operational;
  final String? services;
  final String? consumables;
  final String? otherExpenses;
  final int sheets;

  factory DashboardDailyPoint.fromJson(JsonMap json) => DashboardDailyPoint(
        costDate: IsoDate.tryParse(json['cost_date']) ?? const IsoDate(1970, 1, 1),
        actual: readString(json, 'actual'),
        rawActual: _money(json, 'raw_actual'),
        reconciliationAdjustment: _money(json, 'reconciliation_adjustment'),
        cumulative: readString(json, 'cumulative'),
        npt: _money(json, 'npt'),
        upa: _money(json, 'upa'),
        tangibles: _money(json, 'tangibles'),
        operational: _money(json, 'operational'),
        services: _money(json, 'services'),
        consumables: _money(json, 'consumables'),
        otherExpenses: _money(json, 'other_expenses'),
        sheets: readInt(json, 'sheets') ?? 0,
      );
}

class DashboardSlice {
  const DashboardSlice({
    required this.key,
    required this.label,
    this.count,
    this.days,
    this.planned,
    this.actual,
    this.balance,
    this.utilisationPercent,
    this.share,
  });

  final String key;
  final String label;
  final int? count;
  final String? days;
  final String? planned;
  final String? actual;
  final String? balance;
  final String? utilisationPercent;
  final String? share;

  factory DashboardSlice.fromJson(JsonMap json) => DashboardSlice(
        key: readString(json, 'key'),
        label: readString(json, 'label'),
        count: readInt(json, 'count'),
        days: _money(json, 'days'),
        planned: _money(json, 'planned'),
        actual: _money(json, 'actual'),
        balance: _money(json, 'balance'),
        utilisationPercent: _money(json, 'utilisation_percent'),
        share: _money(json, 'share'),
      );
}

class DashboardSectionRow {
  const DashboardSectionRow({
    this.holeSectionId,
    required this.sectionCode,
    required this.sectionName,
    this.scope = 'drilling',
    this.fromDepth,
    this.toDepth,
    this.actualDepth,
    this.depthUnit = 'm',
    this.plannedDays,
    this.activeDays,
    this.amount,
    this.share,
    this.reached = false,
    this.plannedPhaseCount,
  });

  final String? holeSectionId;
  final String sectionCode;
  final String sectionName;
  final String scope;
  final String? fromDepth;
  final String? toDepth;
  final String? actualDepth;
  final String depthUnit;
  final String? plannedDays;
  final int? activeDays;
  final String? amount;
  final String? share;
  final bool reached;
  final int? plannedPhaseCount;

  factory DashboardSectionRow.fromJson(JsonMap json) => DashboardSectionRow(
        holeSectionId: readStringOrNull(json, 'hole_section_id'),
        sectionCode: readString(json, 'section_code'),
        sectionName: readString(json, 'section_name'),
        scope: readString(json, 'scope', fallback: 'drilling'),
        fromDepth: _money(json, 'from_depth'),
        toDepth: _money(json, 'to_depth'),
        actualDepth: _money(json, 'actual_depth'),
        depthUnit: readString(json, 'depth_unit', fallback: 'm'),
        plannedDays: _money(json, 'planned_days'),
        activeDays: readInt(json, 'active_days'),
        amount: _money(json, 'amount'),
        share: _money(json, 'share'),
        reached: readBool(json, 'reached'),
        plannedPhaseCount: readInt(json, 'planned_phase_count'),
      );
}

class DashboardActivityRow {
  const DashboardActivityRow({
    this.activityId,
    required this.activityCode,
    required this.activityName,
    this.classification = 'Planned',
    this.activeDays,
    this.amount,
    this.share,
    this.subActivityCount,
  });

  final String? activityId;
  final String activityCode;
  final String activityName;
  final String classification;
  final int? activeDays;
  final String? amount;
  final String? share;
  final int? subActivityCount;

  factory DashboardActivityRow.fromJson(JsonMap json) => DashboardActivityRow(
        activityId: readStringOrNull(json, 'activity_id'),
        activityCode: readString(json, 'activity_code'),
        activityName: readString(json, 'activity_name'),
        classification: readString(json, 'classification', fallback: 'Planned'),
        activeDays: readInt(json, 'active_days'),
        amount: _money(json, 'amount'),
        share: _money(json, 'share'),
        subActivityCount: readInt(json, 'sub_activity_count'),
      );
}

class DashboardAlert {
  const DashboardAlert({
    required this.kind,
    required this.severity,
    required this.title,
    required this.detail,
    this.wellId,
  });

  final String kind;

  /// `info`, `warning` or `error`, as the API reports it.
  final String severity;
  final String title;
  final String detail;
  final String? wellId;

  factory DashboardAlert.fromJson(JsonMap json) => DashboardAlert(
        kind: readString(json, 'kind'),
        severity: readString(json, 'severity', fallback: 'info'),
        title: readString(json, 'title'),
        detail: readString(json, 'detail'),
        wellId: readStringOrNull(json, 'well_id'),
      );
}

class DashboardDaySheet {
  const DashboardDaySheet({
    required this.entryId,
    required this.costDate,
    this.afeCode = '',
    this.status = '',
    this.total,
    this.npt,
    this.upa,
    this.actualDepth,
    this.depthUnit = 'm',
    this.warningCount = 0,
  });

  final String entryId;
  final IsoDate costDate;
  final String afeCode;
  final String status;
  final String? total;
  final String? npt;
  final String? upa;
  final String? actualDepth;
  final String depthUnit;
  final int warningCount;

  factory DashboardDaySheet.fromJson(JsonMap json) => DashboardDaySheet(
        entryId: readString(json, 'entry_id'),
        costDate: IsoDate.tryParse(json['cost_date']) ?? const IsoDate(1970, 1, 1),
        afeCode: readString(json, 'afe_code'),
        status: readString(json, 'status'),
        total: _money(json, 'total'),
        npt: _money(json, 'npt'),
        upa: _money(json, 'upa'),
        actualDepth: _money(json, 'actual_depth'),
        depthUnit: readString(json, 'depth_unit', fallback: 'm'),
        warningCount: readInt(json, 'warning_count') ?? 0,
      );
}

class BusinessDashboard {
  const BusinessDashboard({
    required this.generatedAt,
    this.dateFrom,
    this.dateTo,
    this.includeDraft = true,
    this.currency = '',
    this.availableCurrencies = const <String>[],
    this.defaultCurrency = '',
    required this.capabilities,
    required this.filters,
    required this.kpis,
    this.alerts = const <DashboardAlert>[],
    this.wellStatuses = const <DashboardSlice>[],
    this.afeStatuses = const <DashboardSlice>[],
    this.costGroups = const <DashboardSlice>[],
    this.classification = const <DashboardSlice>[],
    this.daily = const <DashboardDailyPoint>[],
    this.rigs = const <DashboardRigRow>[],
    this.wells = const <DashboardWellRow>[],
    this.afes = const <DashboardAfeRow>[],
    this.excludedAfeCount = 0,
    this.excludedEntryCount = 0,
    this.conversionPendingAfes = 0,
    this.synthetic = false,
    this.fixtureId = '',
  });

  /// The API's own timestamp for this payload. The freshness line prefers it
  /// over the device clock, and labels the two differently.
  final String generatedAt;
  final IsoDate? dateFrom;
  final IsoDate? dateTo;
  final bool includeDraft;
  final String currency;
  final List<String> availableCurrencies;
  final String defaultCurrency;
  final DashboardCapabilities capabilities;
  final DashboardFilterOptions filters;
  final DashboardKpis kpis;
  final List<DashboardAlert> alerts;
  final List<DashboardSlice> wellStatuses;
  final List<DashboardSlice> afeStatuses;
  final List<DashboardSlice> costGroups;
  final List<DashboardSlice> classification;
  final List<DashboardDailyPoint> daily;
  final List<DashboardRigRow> rigs;
  final List<DashboardWellRow> wells;
  final List<DashboardAfeRow> afes;
  final int excludedAfeCount;
  final int excludedEntryCount;
  final int conversionPendingAfes;

  /// Synthetic fixtures carry this marker so the UI can label them; a live
  /// response never sets it.
  final bool synthetic;
  final String fixtureId;

  factory BusinessDashboard.fromJson(JsonMap json) => BusinessDashboard(
        generatedAt: readString(json, 'generated_at'),
        dateFrom: IsoDate.tryParse(json['date_from']),
        dateTo: IsoDate.tryParse(json['date_to']),
        includeDraft: readBool(json, 'include_draft', fallback: true),
        currency: readString(json, 'currency'),
        availableCurrencies: readStringList(json, 'available_currencies'),
        defaultCurrency: readString(json, 'default_currency'),
        capabilities: DashboardCapabilities.fromJson(asJsonMap(json['capabilities'])),
        filters: DashboardFilterOptions.fromJson(asJsonMap(json['filters'])),
        kpis: DashboardKpis.fromJson(asJsonMap(json['kpis'])),
        alerts: readList<JsonMap>(json, 'alerts', (JsonMap item) => item)
            .map(DashboardAlert.fromJson)
            .toList(growable: false),
        wellStatuses: readList<JsonMap>(json, 'well_statuses', (JsonMap item) => item)
            .map(DashboardSlice.fromJson)
            .toList(growable: false),
        afeStatuses: readList<JsonMap>(json, 'afe_statuses', (JsonMap item) => item)
            .map(DashboardSlice.fromJson)
            .toList(growable: false),
        costGroups: readList<JsonMap>(json, 'cost_groups', (JsonMap item) => item)
            .map(DashboardSlice.fromJson)
            .toList(growable: false),
        classification: readList<JsonMap>(json, 'classification', (JsonMap item) => item)
            .map(DashboardSlice.fromJson)
            .toList(growable: false),
        daily: readList<JsonMap>(json, 'daily', (JsonMap item) => item)
            .map(DashboardDailyPoint.fromJson)
            .toList(growable: false),
        rigs: readList<JsonMap>(json, 'rigs', (JsonMap item) => item)
            .map(DashboardRigRow.fromJson)
            .toList(growable: false),
        wells: readList<JsonMap>(json, 'wells', (JsonMap item) => item)
            .map(DashboardWellRow.fromJson)
            .toList(growable: false),
        afes: readList<JsonMap>(json, 'afes', (JsonMap item) => item)
            .map(DashboardAfeRow.fromJson)
            .toList(growable: false),
        excludedAfeCount: readInt(json, 'excluded_afe_count') ?? 0,
        excludedEntryCount: readInt(json, 'excluded_entry_count') ?? 0,
        conversionPendingAfes: readInt(json, 'conversion_pending_afes') ?? 0,
        synthetic: readBool(json, 'synthetic'),
        fixtureId: readString(json, 'fixture_id'),
      );

  /// The currency every figure is denominated in: the response echoes the
  /// applied currency, falling back to the workspace default.
  String get effectiveCurrency => currency.isNotEmpty ? currency : defaultCurrency;

  bool get isEmptyScope => wells.isEmpty && afes.isEmpty && daily.isEmpty;
}

class DashboardWellDetail {
  const DashboardWellDetail({
    required this.well,
    this.afes = const <DashboardAfeRow>[],
    this.daily = const <DashboardDailyPoint>[],
    this.sheets = const <DashboardDaySheet>[],
    this.classification = const <DashboardSlice>[],
    this.costGroups = const <DashboardSlice>[],
    this.activities = const <DashboardActivityRow>[],
    this.sections = const <DashboardSectionRow>[],
    this.notes = const <String>[],
    this.synthetic = false,
    this.fixtureId = '',
  });

  final DashboardWellRow well;
  final List<DashboardAfeRow> afes;
  final List<DashboardDailyPoint> daily;
  final List<DashboardDaySheet> sheets;
  final List<DashboardSlice> classification;
  final List<DashboardSlice> costGroups;
  final List<DashboardActivityRow> activities;
  final List<DashboardSectionRow> sections;
  final List<String> notes;
  final bool synthetic;
  final String fixtureId;

  factory DashboardWellDetail.fromJson(JsonMap json) => DashboardWellDetail(
        well: DashboardWellRow.fromJson(asJsonMap(json['well'])),
        afes: readList<JsonMap>(json, 'afes', (JsonMap item) => item)
            .map(DashboardAfeRow.fromJson)
            .toList(growable: false),
        daily: readList<JsonMap>(json, 'daily', (JsonMap item) => item)
            .map(DashboardDailyPoint.fromJson)
            .toList(growable: false),
        sheets: readList<JsonMap>(json, 'sheets', (JsonMap item) => item)
            .map(DashboardDaySheet.fromJson)
            .toList(growable: false),
        classification: readList<JsonMap>(json, 'classification', (JsonMap item) => item)
            .map(DashboardSlice.fromJson)
            .toList(growable: false),
        costGroups: readList<JsonMap>(json, 'cost_groups', (JsonMap item) => item)
            .map(DashboardSlice.fromJson)
            .toList(growable: false),
        activities: readList<JsonMap>(json, 'activities', (JsonMap item) => item)
            .map(DashboardActivityRow.fromJson)
            .toList(growable: false),
        sections: readList<JsonMap>(json, 'sections', (JsonMap item) => item)
            .map(DashboardSectionRow.fromJson)
            .toList(growable: false),
        notes: readStringList(json, 'notes'),
        synthetic: readBool(json, 'synthetic'),
        fixtureId: readString(json, 'fixture_id'),
      );
}
