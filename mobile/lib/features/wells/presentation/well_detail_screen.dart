/// One well: identity, AFE positions, daily expenditure trend, activities and
/// sections. Every figure is the API's; the operator-scope chips change the
/// request, not the arithmetic.
library;

import 'package:flutter/material.dart';

import '../../../app/app_scope.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/design_tokens.dart';
import '../../../core/format/money_format.dart';
import '../../../core/time/timestamps.dart';
import '../../../shared/charts/chart_data_table.dart';
import '../../../shared/charts/chart_models.dart';
import '../../../shared/layout/responsive.dart';
import '../../../shared/state/pilot_loader.dart';
import '../../../shared/widgets/chart_panel.dart';
import '../../../shared/widgets/kpi_card.dart';
import '../../../shared/widgets/state_views.dart';
import '../../../shared/widgets/surface.dart';
import '../../dashboard/data/dashboard_models.dart';
import '../../dashboard/data/dashboard_presenter.dart';
import '../../dashboard/presentation/widgets/well_row_card.dart';

class WellDetailScreen extends StatefulWidget {
  const WellDetailScreen({super.key, required this.wellId, required this.wellCode});

  final String wellId;
  final String wellCode;

  @override
  State<WellDetailScreen> createState() => _WellDetailScreenState();
}

class _WellDetailScreenState extends State<WellDetailScreen> {
  int? _selectedDay;

  @override
  Widget build(BuildContext context) {
    final dependencies = AppScope.of(context);
    final palette = PilotTheme.paletteOf(context);
    return Scaffold(
      backgroundColor: palette.canvas,
      appBar: AppBar(
        title: Text(widget.wellCode),
        actions: <Widget>[
          IconButton(
            tooltip: 'Refresh this well',
            onPressed: () => setState(() {}),
            icon: const Icon(Icons.refresh, size: 20),
          ),
        ],
      ),
      body: ListenableBuilder(
        listenable: dependencies.filters,
        builder: (BuildContext context, Widget? _) => PilotLoader<DashboardWellDetail>(
          watch: '${dependencies.filters.revision}|${widget.wellId}',
          load: () => dependencies.api.fetchWellDetail(
            wellId: widget.wellId,
            filters: dependencies.filters.value,
          ),
          builder: (BuildContext context, PilotSnapshot<DashboardWellDetail> snapshot) =>
              _body(context, snapshot),
        ),
      ),
    );
  }

  Widget _body(BuildContext context, PilotSnapshot<DashboardWellDetail> snapshot) {
    final dependencies = AppScope.of(context);
    final session = dependencies.session;
    final detail = snapshot.data;

    if (detail == null && snapshot.failure != null) {
      return PilotPage(
        refreshIndicator: true,
        onRefresh: snapshot.reload,
        children: <Widget>[
          SectionCard(
            title: widget.wellCode,
            subtitle: 'The well could not be read',
            child: snapshot.failure!.isRestriction
                ? RestrictedPanel(
                    title: 'This account cannot read this well',
                    message: snapshot.failure!.message,
                  )
                : FailurePanel(
                    failure: snapshot.failure!,
                    onRetry: snapshot.reload,
                    onSignOut: () => session.signOut(),
                  ),
          ),
        ],
      );
    }
    if (detail == null) {
      return const PilotPage(children: <Widget>[LoadingPanel(label: 'Reading the well\u2026')]);
    }

    final well = detail.well;
    final currency = well.currency.isEmpty ? '' : well.currency;
    final filters = dependencies.filters.value;
    final columns = Responsive.kpiColumns(context, maximum: 4);
    final trend = ChartSeriesFactory.daily(detail.daily, currency);
    final selected = _selectedDay;

    return PilotPage(
      refreshIndicator: true,
      onRefresh: snapshot.reload,
      children: <Widget>[
        if (detail.synthetic) ...<Widget>[
          SyntheticBanner(fixtureId: detail.fixtureId),
          PilotGaps.sm,
        ],
        if (snapshot.isStale) ...<Widget>[
          StaleBanner(failure: snapshot.failure!, onRetry: snapshot.reload),
          PilotGaps.sm,
        ],
        _header(context, well),
        PilotGaps.md,
        _scopeChips(context),
        PilotGaps.md,
        AdaptiveGrid(
          columns: columns,
          minItemWidth: 150,
          children: <Widget>[
            KpiCard(
              label: 'Effective AFE',
              value: formatMoneyKpi(well.effectiveAfeAmount, currency),
              caption: 'estimate ${formatMoneyKpi(well.afeAmount, currency)}',
            ),
            KpiCard(
              label: 'Recorded cost',
              value: formatMoneyKpi(well.actualAmount, currency),
              caption: '${formatCount(well.sheets)} sheet(s) \u00b7 ${formatCount(well.draftSheets)} draft',
            ),
            KpiCard(
              label: 'Balance',
              value: formatMoneyKpi(well.afeBalance, currency),
              tone: (well.overBudget) ? 'error' : 'neutral',
              caption: well.overBudget ? 'Over the effective AFE' : 'Within the effective AFE',
            ),
            KpiCard(
              label: 'Utilisation',
              value: formatPercent(well.utilisationPercent),
              caption: 'unavailable when the AFE is zero',
            ),
            KpiCard(
              label: 'Planned days',
              value: formatDays(well.plannedDays),
              caption: 'drilling ${formatDays(well.drillingPlannedDays)} \u00b7 completion '
                  '${formatDays(well.completionPlannedDays)}',
            ),
            KpiCard(
              label: 'Elapsed days',
              value: formatDays(well.actualDays),
              caption: well.actualDaysBasis.isEmpty
                  ? '${formatCount(well.recordedDays)} recorded'
                  : 'basis ${well.actualDaysBasis}',
            ),
            KpiCard(
              label: 'NPT / UPA days',
              value: '${formatDays(well.nptDays, digits: 2)} / ${formatDays(well.upaDays, digits: 2)}',
              caption: 'from the daily cost register',
            ),
            KpiCard(
              label: 'Depth progress',
              value: formatPercent(well.depthProgressPercent),
              caption: '${formatDepth(well.actualDepth, well.depthUnit)} of '
                  '${formatDepth(well.plannedDepth, well.depthUnit)}',
            ),
          ],
        ),
        PilotGaps.md,
        TrendChartPanel(
          title: 'Daily expenditure',
          caption: 'Currency $currency \u00b7 ${detail.daily.length} cost date(s) \u00b7 '
              '${filters.draftLabel.toLowerCase()}',
          series: trend,
          valueAxisLabel: 'Cost per day',
          selectedIndex: selected,
          onPointSelected: (int index) => setState(() => _selectedDay = index),
          selectedDetail: selected != null && selected < trend.points.length
              ? trend.points[selected].detail
              : '',
          tableColumns: DashboardPresentation.dailyTableColumns,
          tableRows: DashboardPresentation.dailyTableRows(detail.daily, currency),
          emptyTitle: 'No daily expenditure in this scope',
          emptyMessage: 'No daily cost sheet falls inside the selected period, path or scope.',
        ),
        PilotGaps.md,
        SectionCard(
          title: 'AFE positions',
          subtitle: 'One row per AFE on this well, in its own currency',
          child: detail.afes.isEmpty
              ? const RestrictedPanel(
                  title: 'No AFE position is available',
                  message: 'Either this account cannot read AFE amounts (afe:read) or the scope '
                      'has no AFE. Nothing is shown rather than a placeholder figure.',
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    for (var index = 0; index < detail.afes.length; index += 1) ...<Widget>[
                      if (index > 0) const SizedBox(height: PilotSpace.sm),
                      _AfePositionCard(afe: detail.afes[index], fallbackCurrency: currency),
                    ],
                  ],
                ),
        ),
        PilotGaps.md,
        SliceChartPanel(
          title: 'Classification',
          caption: 'Planned, NPT and UPA for this well and scope',
          items: DashboardPresentation.classificationItemsFor(detail.classification, detail.daily),
          tableColumns: DashboardPresentation.sliceTableColumns,
          tableRows: DashboardPresentation.sliceTableRows(detail.classification, currency),
        ),
        if (detail.costGroups.isNotEmpty) ...<Widget>[
          PilotGaps.md,
          SliceChartPanel(
            title: 'Cost groups',
            caption: 'Where the recorded cost sits',
            items: DashboardPresentation.costGroupItemsFor(detail.costGroups),
            tableColumns: DashboardPresentation.sliceTableColumns,
            tableRows: DashboardPresentation.sliceTableRows(detail.costGroups, currency),
          ),
        ],
        if (detail.activities.isNotEmpty) ...<Widget>[
          PilotGaps.md,
          SectionCard(
            title: 'Activities',
            subtitle: 'Contributing activities, with their classification',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                for (var index = 0; index < detail.activities.length; index += 1) ...<Widget>[
                  if (index > 0) const Divider(height: PilotSpace.lg),
                  _ActivityRow(activity: detail.activities[index], currency: currency),
                ],
              ],
            ),
          ),
        ],
        if (detail.sections.isNotEmpty) ...<Widget>[
          PilotGaps.md,
          SectionCard(
            title: 'Well sections',
            subtitle: 'PH, MH and ST stay identifiable beneath one well',
            child: ChartDataTable(
              columns: const <TableColumnSpec>[
                TableColumnSpec('Section'),
                TableColumnSpec('Scope'),
                TableColumnSpec('From', numeric: true),
                TableColumnSpec('To', numeric: true),
                TableColumnSpec('Reached'),
                TableColumnSpec('Planned days', numeric: true),
              ],
              rows: detail.sections
                  .map(
                    (DashboardSectionRow section) => TableRowSpec(<String>[
                      '${section.sectionCode} ${section.sectionName}',
                      section.scope,
                      formatDepth(section.fromDepth, section.depthUnit),
                      formatDepth(section.toDepth, section.depthUnit),
                      section.reached ? 'Yes' : 'No',
                      formatDays(section.plannedDays),
                    ]),
                  )
                  .toList(growable: false),
            ),
          ),
        ],
        if (detail.sheets.isNotEmpty) ...<Widget>[
          PilotGaps.md,
          SectionCard(
            title: 'Recent daily cost sheets',
            subtitle: 'Read-only list. Opening an entry is a later stage of the plan.',
            child: ChartDataTable(
              columns: const <TableColumnSpec>[
                TableColumnSpec('Cost date'),
                TableColumnSpec('AFE'),
                TableColumnSpec('Status'),
                TableColumnSpec('Total', numeric: true),
                TableColumnSpec('Warnings', numeric: true),
              ],
              rows: detail.sheets
                  .map(
                    (DashboardDaySheet sheet) => TableRowSpec(<String>[
                      sheet.costDate.display,
                      sheet.afeCode,
                      sheet.status,
                      formatMoneyFull(sheet.total, currency),
                      formatCount(sheet.warningCount),
                    ]),
                  )
                  .toList(growable: false),
            ),
          ),
        ],
        if (detail.notes.isNotEmpty) ...<Widget>[
          PilotGaps.md,
          SectionCard(
            title: 'Notes from the API',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                for (final note in detail.notes) ...<Widget>[
                  MetaLine(text: note, icon: Icons.notes_outlined),
                  PilotGaps.xs,
                ],
              ],
            ),
          ),
        ],
        PilotGaps.md,
        MetaLine(
          text: 'Fetched ${snapshot.fetchedAt == null ? 'just now' : formatFetchTime(snapshot.fetchedAt!)} '
              '\u00b7 source ${AppScope.of(context).session.dataSourceLabel}',
          icon: Icons.schedule,
        ),
        PilotGaps.lg,
      ],
    );
  }

  Widget _header(BuildContext context, DashboardWellRow well) {
    final palette = PilotTheme.paletteOf(context);
    return Container(
      padding: const EdgeInsets.all(PilotSpace.lg),
      decoration: BoxDecoration(
        color: palette.paper,
        borderRadius: BorderRadius.circular(PilotRadius.md),
        border: Border.all(color: palette.rule),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      well.wellCode,
                      style: TextStyle(
                        fontSize: PilotType.h1,
                        fontWeight: FontWeight.w700,
                        color: palette.text,
                      ),
                    ),
                    Text(
                      well.wellName,
                      style: TextStyle(fontSize: PilotType.label, color: palette.muted),
                    ),
                    const SizedBox(height: PilotSpace.xxs),
                    Text(
                      '${well.rigCode} \u00b7 ${well.rigName} \u00b7 '
                      '${well.block.isEmpty ? 'No block' : well.block}',
                      style: TextStyle(fontSize: PilotType.meta, color: palette.meta),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: PilotSpace.sm),
              StatusTag(label: well.status.toUpperCase(), tone: wellStatusTone(well.status)),
            ],
          ),
          const SizedBox(height: PilotSpace.md),
          Wrap(
            spacing: PilotSpace.lg,
            runSpacing: PilotSpace.sm,
            children: <Widget>[
              MiniStat(label: 'Planned depth', value: formatDepth(well.plannedDepth, well.depthUnit)),
              MiniStat(label: 'Actual depth', value: formatDepth(well.actualDepth, well.depthUnit)),
              MiniStat(label: 'Sections', value: formatCount(well.sectionCount)),
              MiniStat(
                label: 'First cost date',
                value: well.firstCostDate?.display ?? unavailableFigure,
              ),
              MiniStat(
                label: 'Last cost date',
                value: well.lastCostDate?.display ?? unavailableFigure,
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _scopeChips(BuildContext context) {
    final scope = AppScope.read(context).filters;
    final palette = PilotTheme.paletteOf(context);
    final current = scope.value.scope;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          'OPERATOR SCOPE',
          style: TextStyle(
            fontSize: PilotType.micro,
            fontWeight: FontWeight.w700,
            letterSpacing: 0.5,
            color: palette.meta,
          ),
        ),
        const SizedBox(height: PilotSpace.xs),
        Wrap(
          spacing: PilotSpace.sm,
          children: <Widget>[
            ChoiceChip(
              label: const Text('Whole well'),
              selected: current.isEmpty,
              onSelected: (_) => scope.setScope(''),
            ),
            ChoiceChip(
              label: const Text('Drilling'),
              selected: current == 'drilling',
              onSelected: (bool selected) => scope.setScope(selected ? 'drilling' : ''),
            ),
            ChoiceChip(
              label: const Text('Completion'),
              selected: current == 'completion',
              onSelected: (bool selected) => scope.setScope(selected ? 'completion' : ''),
            ),
          ],
        ),
      ],
    );
  }
}

class _AfePositionCard extends StatelessWidget {
  const _AfePositionCard({required this.afe, required this.fallbackCurrency});

  final DashboardAfeRow afe;
  final String fallbackCurrency;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final currency = afe.currency.isEmpty ? fallbackCurrency : afe.currency;
    return PlainPanel(
      background: palette.paper,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      afe.afeCode,
                      style: TextStyle(
                        fontSize: PilotType.label,
                        fontWeight: FontWeight.w700,
                        color: palette.text,
                      ),
                    ),
                    Text(
                      '${afe.afeName} \u00b7 ${afe.afeType} \u00b7 ${afe.configurationScope}',
                      style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
                    ),
                  ],
                ),
              ),
              Wrap(
                spacing: PilotSpace.xs,
                runSpacing: PilotSpace.xs,
                children: <Widget>[
                  StatusTag(
                    label: afe.status.isEmpty ? 'UNKNOWN' : afe.status.toUpperCase(),
                    tone: afe.status == 'approval' ? 'success' : 'neutral',
                  ),
                  StatusTag(label: currency.isEmpty ? 'NO CURRENCY' : currency, tone: 'neutral'),
                  if (afe.overBudget) const StatusTag(label: 'OVER AFE', tone: 'error'),
                  if (afe.conversionPending)
                    const StatusTag(label: 'CONVERSION PENDING', tone: 'warning'),
                  if (afe.hasSowAdjustment)
                    StatusTag(
                      label: 'SOW REV ${afe.sowRevision ?? '-'}',
                      tone: 'info',
                    ),
                ],
              ),
            ],
          ),
          const SizedBox(height: PilotSpace.sm),
          Wrap(
            spacing: PilotSpace.lg,
            runSpacing: PilotSpace.sm,
            children: <Widget>[
              MiniStat(label: 'AFE amount', value: formatMoneyFull(afe.afeAmount, currency)),
              MiniStat(
                label: 'Adjustments',
                value: formatMoneyFull(afe.sowAdjustedAmount, currency),
              ),
              MiniStat(
                label: 'Effective AFE',
                value: formatMoneyFull(afe.effectiveAfeAmount, currency),
              ),
              MiniStat(
                label: 'Recorded',
                value: afe.actualAmount == null
                    ? unavailableFigure
                    : formatMoneyFull(afe.actualAmount, currency),
                caption: afe.actualAmount == null ? 'not returned for this position' : null,
              ),
              MiniStat(label: 'Balance', value: formatMoneyFull(afe.afeBalance, currency)),
              MiniStat(label: 'Utilisation', value: formatPercent(afe.utilisationPercent)),
            ],
          ),
          if (afe.actualAmount == null)
            Padding(
              padding: const EdgeInsets.only(top: PilotSpace.sm),
              child: MetaLine(
                text: 'This position is held in ${afe.currency.isEmpty ? 'another currency' : afe.currency} '
                    'and is excluded from the ${fallbackCurrency} roll-up rather than converted here.',
                icon: Icons.currency_exchange,
              ),
            ),
        ],
      ),
    );
  }
}

class _ActivityRow extends StatelessWidget {
  const _ActivityRow({required this.activity, required this.currency});

  final DashboardActivityRow activity;
  final String currency;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                '${activity.activityCode} \u00b7 ${activity.activityName}',
                style: TextStyle(fontSize: PilotType.label, color: palette.text),
              ),
              Text(
                '${formatCount(activity.subActivityCount)} sub-activit(ies) \u00b7 '
                '${formatCount(activity.activeDays)} active day(s)',
                style: TextStyle(fontSize: PilotType.micro, color: palette.meta),
              ),
            ],
          ),
        ),
        StatusTag(
          label: activity.classification.toUpperCase(),
          tone: activity.classification == 'NPT'
              ? 'error'
              : activity.classification == 'UPA'
                  ? 'warning'
                  : 'success',
        ),
        const SizedBox(width: PilotSpace.sm),
        Text(
          formatMoneyFull(activity.amount, currency),
          style: TextStyle(
            fontSize: PilotType.body,
            fontWeight: FontWeight.w700,
            color: palette.text,
          ),
        ),
      ],
    );
  }
}
