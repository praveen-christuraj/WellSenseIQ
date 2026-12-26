/// The Business Dashboard.
///
/// One payload, three cuts: KPI cards, two charts with accessible data tables,
/// and the wells and AFE positions behind them. Tapping a figure drills into the
/// list it came from; nothing is recomputed on the device.
library;

import 'package:flutter/material.dart';

import '../../../app/app_scope.dart';
import '../../../app/nav_destinations.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/design_tokens.dart';
import '../../../core/format/money_format.dart';
import '../../../core/time/timestamps.dart';
import '../../../shared/charts/chart_models.dart';
import '../../../shared/charts/slice_bars.dart';
import '../../../shared/layout/responsive.dart';
import '../../../shared/state/pilot_loader.dart';
import '../../../shared/widgets/chart_panel.dart';
import '../../../shared/widgets/kpi_card.dart';
import '../../../shared/widgets/state_views.dart';
import '../../../shared/widgets/surface.dart';
import '../../wells/presentation/well_detail_screen.dart';
import '../data/dashboard_models.dart';
import '../data/dashboard_presenter.dart';
import 'widgets/filter_actions.dart';
import 'widgets/well_row_card.dart';

class DashboardScreen extends StatelessWidget {
  const DashboardScreen({super.key, required this.onSelectDestination});

  final void Function(PilotDestination destination) onSelectDestination;

  @override
  Widget build(BuildContext context) {
    final dependencies = AppScope.of(context);
    return ListenableBuilder(
      listenable: dependencies.filters,
      builder: (BuildContext context, Widget? _) => PilotLoader<BusinessDashboard>(
        watch: dependencies.filters.revision,
        load: () => dependencies.api.fetchDashboard(dependencies.filters.value),
        builder: (BuildContext context, PilotSnapshot<BusinessDashboard> snapshot) =>
            _DashboardBody(snapshot: snapshot, onSelectDestination: onSelectDestination),
      ),
    );
  }
}

class _DashboardBody extends StatefulWidget {
  const _DashboardBody({required this.snapshot, required this.onSelectDestination});

  final PilotSnapshot<BusinessDashboard> snapshot;
  final void Function(PilotDestination destination) onSelectDestination;

  @override
  State<_DashboardBody> createState() => _DashboardBodyState();
}

class _DashboardBodyState extends State<_DashboardBody> {
  final GlobalKey _afePanelKey = GlobalKey();
  int? _selectedDay;
  bool _showCumulative = false;

  void _scrollTo(GlobalKey key) {
    final context = key.currentContext;
    if (context == null) {
      return;
    }
    Scrollable.ensureVisible(
      context,
      duration: const Duration(milliseconds: 170),
      alignment: 0.05,
    );
  }

  @override
  Widget build(BuildContext context) {
    final dependencies = AppScope.of(context);
    final snapshot = widget.snapshot;
    final data = snapshot.data;
    final session = dependencies.session;

    if (data == null && snapshot.failure != null) {
      return PilotPage(
        refreshIndicator: true,
        onRefresh: snapshot.reload,
        children: <Widget>[
          SectionCard(
            title: 'Business Dashboard',
            subtitle: 'Nothing could be read for these filters',
            child: snapshot.failure!.isRestriction
                ? RestrictedPanel(
                    title: 'This account cannot read the dashboard',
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
    if (data == null) {
      return const PilotPage(children: <Widget>[LoadingPanel(label: 'Building the dashboard\u2026')]);
    }

    final dashboard = data;
    final filters = dependencies.filters.value;
    final currency = dashboard.effectiveCurrency;
    final capabilities = dashboard.capabilities;
    final kpis = dashboard.kpis;
    final columns = Responsive.kpiColumns(context, maximum: 4);
    final trend = _showCumulative
        ? DashboardPresentation.cumulativeSeries(dashboard)
        : DashboardPresentation.dailyActualSeries(dashboard);
    final selected = _selectedDay;

    return PilotPage(
      refreshIndicator: true,
      onRefresh: snapshot.reload,
      children: <Widget>[
        if (dashboard.synthetic) ...<Widget>[
          SyntheticBanner(fixtureId: dashboard.fixtureId),
          PilotGaps.sm,
        ],
        if (snapshot.isStale) ...<Widget>[
          StaleBanner(
            failure: snapshot.failure!,
            onRetry: snapshot.reload,
            fetchedAtLabel: snapshot.fetchedAt == null
                ? ''
                : 'Fetched ${formatFetchTime(snapshot.fetchedAt!)}',
          ),
          PilotGaps.sm,
        ],
        ScopeSummaryBar(
          periodLabel: filters.periodLabel,
          currencyLabel: currency.isEmpty ? 'Workspace currency' : currency,
          draftLabel: filters.draftLabel,
          freshnessLabel: <String>[
            if (dashboard.generatedAt.isNotEmpty) 'API timestamp ${formatApiTimestamp(dashboard.generatedAt)}',
            if (snapshot.fetchedAt != null) 'fetched ${formatFetchTime(snapshot.fetchedAt!)}',
            if (kpis.draftWells != null && kpis.draftWells! > 0 && !filters.includeDrafts)
              '${formatCount(kpis.draftWells)} well(s) hold draft sheets that are excluded',
          ].join(' \u00b7 '),
          onTap: () => openFilterSheetFor(
            context,
            dashboard.filters,
            draftsAllowed: capabilities.actuals && (session.user?.canReadActuals ?? false),
          ),
        ),
        PilotGaps.sm,
        _rigChips(context, dashboard),
        PilotGaps.md,
        AdaptiveGrid(
          columns: columns,
          minItemWidth: 150,
          children: <Widget>[
            KpiCard(
              label: 'Rigs / wells',
              value: '${formatCount(kpis.rigs)} / ${formatCount(kpis.wells)}',
              caption: 'active ${formatCount(kpis.activeWells)} \u00b7 completed '
                  '${formatCount(kpis.completedWells)}',
              restricted: !capabilities.plan,
              onTap: () => widget.onSelectDestination(PilotDestination.wells),
              tapHint: 'Open the well list',
            ),
            KpiCard(
              label: 'AFEs in scope',
              value: formatCount(kpis.afes),
              caption: '${formatCount(kpis.conversionPendingAfes)} conversion pending',
              restricted: !capabilities.budget,
              onTap: () => _scrollTo(_afePanelKey),
              tapHint: 'See the AFE positions',
            ),
            KpiCard(
              label: 'Effective AFE',
              value: formatMoneyKpi(kpis.effectiveAfeAmount, currency),
              caption: 'estimate ${formatMoneyKpi(kpis.afeAmount, currency)} plus '
                  '${formatMoneyKpi(kpis.sowAdjustedAmount, currency)} adjustments',
              restricted: !capabilities.budget,
              onTap: () => _scrollTo(_afePanelKey),
              tapHint: 'See the AFE positions',
            ),
            KpiCard(
              label: 'Recorded cost',
              value: formatMoneyKpi(kpis.actualAmount, currency),
              caption: kpis.hasAnyReconciliation
                  ? 'reconciled; raw ${formatMoneyKpi(kpis.rawActualAmount, currency)}'
                  : 'submitted daily cost sheets',
              restricted: !capabilities.actuals,
              onTap: () => _scrollTo(_afePanelKey),
              tapHint: 'See the contributing AFEs',
            ),
            KpiCard(
              label: 'AFE balance',
              value: formatMoneyKpi(kpis.afeBalance, currency),
              caption: 'effective AFE less recorded cost',
              tone: _balanceTone(kpis.afeBalance),
              restricted: !capabilities.budget || !capabilities.actuals,
            ),
            KpiCard(
              label: 'Utilisation',
              value: formatPercent(kpis.utilisationPercent),
              caption: 'a zero denominator shows as unavailable, never 0%',
              restricted: !capabilities.budget || !capabilities.actuals,
            ),
            KpiCard(
              label: 'Planned days',
              value: formatDays(kpis.plannedDays),
              caption: 'plan-level, not date-bound',
              restricted: !capabilities.plan,
            ),
            KpiCard(
              label: 'Elapsed days',
              value: formatDays(kpis.actualDays),
              caption: kpis.actualDaysBasis.isEmpty
                  ? '${formatCount(kpis.recordedDays)} recorded cost dates'
                  : 'basis ${kpis.actualDaysBasis}',
              restricted: !capabilities.actuals,
            ),
            KpiCard(
              label: 'NPT days',
              value: formatDays(kpis.nptDays, digits: 2),
              caption: 'non-productive time in the period',
              restricted: !capabilities.actuals,
            ),
            KpiCard(
              label: 'UPA days',
              value: formatDays(kpis.upaDays, digits: 2),
              caption: 'unplanned activity in the period',
              restricted: !capabilities.actuals,
            ),
            KpiCard(
              label: 'Wells over AFE',
              value: formatCount(kpis.overBudgetWells),
              caption: '${formatCount(kpis.overBudgetAfes)} AFE position(s) over budget',
              tone: (kpis.overBudgetWells > 0) ? 'error' : 'neutral',
              restricted: !capabilities.budget || !capabilities.actuals,
            ),
            KpiCard(
              label: 'Depth progress',
              value: formatPercent(kpis.depthProgressPercent),
              caption: '${formatDepth(kpis.actualDepth, kpis.depthUnit)} of '
                  '${formatDepth(kpis.plannedDepth, kpis.depthUnit)}',
              restricted: !capabilities.plan,
            ),
          ],
        ),
        PilotGaps.md,
        _CostTrendCard(
          dashboard: dashboard,
          showCumulative: _showCumulative,
          onToggle: (bool value) => setState(() {
            _showCumulative = value;
            _selectedDay = null;
          }),
          selectedIndex: selected,
          onPointSelected: (int index) => setState(() => _selectedDay = index),
          series: trend,
        ),
        PilotGaps.md,
        SliceChartPanel(
          title: 'Cost classification',
          caption: 'Planned, NPT and UPA as the API reports them for this scope',
          items: DashboardPresentation.classificationItems(dashboard),
          tableColumns: DashboardPresentation.sliceTableColumns,
          tableRows: DashboardPresentation.sliceTableRows(dashboard.classification, currency),
          emptyMessage: capabilities.actuals
              ? 'No classified cost in this scope.'
              : 'Classification needs daily-cost:read.',
        ),
        PilotGaps.md,
        SliceChartPanel(
          title: 'Cost groups',
          caption: 'Services, consumables, tangibles and other expenses',
          items: DashboardPresentation.costGroupItems(dashboard),
          tableColumns: DashboardPresentation.sliceTableColumns,
          tableRows: DashboardPresentation.sliceTableRows(dashboard.costGroups, currency),
          emptyMessage: capabilities.actuals
              ? 'No cost groups in this scope.'
              : 'Cost groups need daily-cost:read.',
        ),
        PilotGaps.md,
        SectionCard(
          key: _afePanelKey,
          title: 'AFE positions',
          subtitle: 'Effective AFE, recorded cost and balance per AFE in this scope',
          child: !capabilities.budget
              ? const RestrictedPanel(
                  title: 'AFE positions are not available to this account',
                  message: 'The API does not return AFE amounts without afe:read. Nothing is '
                      'shown rather than a placeholder figure.',
                )
              : dashboard.afes.isEmpty
                  ? const EmptyPanel(
                      title: 'No AFE in this scope',
                      message: 'Widen the filters, or confirm that AFEs exist for these wells.',
                      icon: Icons.receipt_long_outlined,
                    )
                  : Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        for (var index = 0; index < dashboard.afes.length; index += 1) ...<Widget>[
                          if (index > 0) const SizedBox(height: PilotSpace.sm),
                          _AfeRow(afe: dashboard.afes[index], currency: currency),
                        ],
                      ],
                    ),
        ),
        PilotGaps.md,
        SectionCard(
          title: 'Wells in scope',
          subtitle: '${formatCount(dashboard.wells.length)} well(s) \u00b7 tap a row for the well detail',
          child: dashboard.wells.isEmpty
              ? const EmptyPanel(
                  title: 'No wells match these filters',
                  message: 'Clear the rig, well or status filter to widen the scope.',
                  icon: Icons.search_off_outlined,
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    for (var index = 0; index < dashboard.wells.length; index += 1) ...<Widget>[
                      if (index > 0) const SizedBox(height: PilotSpace.sm),
                      WellRowCard(
                        well: dashboard.wells[index],
                        currency: currency,
                        showBudget: capabilities.budget,
                        showActuals: capabilities.actuals,
                        onTap: () => _openWell(context, dashboard.wells[index], dashboard),
                      ),
                    ],
                  ],
                ),
        ),
        PilotGaps.lg,
      ],
    );
  }

  void _openWell(BuildContext context, DashboardWellRow well, BusinessDashboard dashboard) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (BuildContext routeContext) => WellDetailScreen(
          wellId: well.wellId,
          wellCode: well.wellCode,
        ),
      ),
    );
  }

  Widget _rigChips(BuildContext context, BusinessDashboard dashboard) {
    final scope = AppScope.read(context).filters;
    final palette = PilotTheme.paletteOf(context);
    final rigs = dashboard.filters.rigs;
    if (rigs.isEmpty) {
      return const SizedBox.shrink();
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          'RIG FILTER',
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
          runSpacing: PilotSpace.xs,
          children: <Widget>[
            ChoiceChip(
              label: const Text('All rigs'),
              selected: scope.value.rigId.isEmpty,
              onSelected: (_) => scope.setRig(''),
            ),
            for (final rig in rigs)
              ChoiceChip(
                label: Text(rig.label),
                selected: scope.value.rigId == rig.id,
                onSelected: (bool selected) => scope.setRig(selected ? rig.id : ''),
              ),
          ],
        ),
      ],
    );
  }

  static String _balanceTone(String? balance) {
    final value = balance == null ? null : double.tryParse(balance);
    if (value == null) {
      return 'neutral';
    }
    return value < 0 ? 'error' : 'neutral';
  }
}

class _CostTrendCard extends StatelessWidget {
  const _CostTrendCard({
    required this.dashboard,
    required this.showCumulative,
    required this.onToggle,
    required this.selectedIndex,
    required this.onPointSelected,
    required this.series,
  });

  final BusinessDashboard dashboard;
  final bool showCumulative;
  final ValueChanged<bool> onToggle;
  final int? selectedIndex;
  final ValueChanged<int> onPointSelected;
  final ChartSeries series;

  @override
  Widget build(BuildContext context) {
    final currency = dashboard.effectiveCurrency;
    final selected = selectedIndex;
    final detail = selected != null && selected < series.points.length
        ? series.points[selected].detail
        : '';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Row(
          children: <Widget>[
            Expanded(
              child: Text(
                'Cost trend',
                style: TextStyle(
                  fontSize: PilotType.micro,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 0.5,
                  color: PilotTheme.paletteOf(context).meta,
                ),
              ),
            ),
            SegmentedButton<bool>(
              showSelectedIcon: false,
              style: ButtonStyle(
                visualDensity: VisualDensity.compact,
                textStyle: WidgetStateProperty.all(
                  const TextStyle(fontSize: PilotType.meta),
                ),
              ),
              segments: const <ButtonSegment<bool>>[
                ButtonSegment<bool>(value: false, label: Text('Per day')),
                ButtonSegment<bool>(value: true, label: Text('Running total')),
              ],
              selected: <bool>{showCumulative},
              onSelectionChanged: (Set<bool> values) => onToggle(values.first),
            ),
          ],
        ),
        const SizedBox(height: PilotSpace.xs),
        TrendChartPanel(
          title: showCumulative ? 'Running total recorded cost' : 'Recorded cost by day',
          caption: 'Currency $currency \u00b7 ${dashboard.daily.length} cost date(s) \u00b7 '
              'the date range applies to these actuals',
          series: series,
          valueAxisLabel: showCumulative ? 'Running total' : 'Cost per day',
          selectedIndex: selected,
          onPointSelected: onPointSelected,
          selectedDetail: detail,
          tableColumns: DashboardPresentation.dailyTableColumns,
          tableRows: DashboardPresentation.dailyTableRows(dashboard.daily, currency),
          emptyTitle: 'No recorded cost in this scope',
          emptyMessage: dashboard.capabilities.actuals
              ? 'No daily cost sheet falls inside the selected period for these filters. The '
                  'plan and AFE figures above are not date-bound.'
              : 'The daily trend needs daily-cost:read.',
        ),
      ],
    );
  }
}

class _AfeRow extends StatelessWidget {
  const _AfeRow({required this.afe, required this.currency});

  final DashboardAfeRow afe;
  final String currency;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final afeCurrency = afe.currency.isEmpty ? currency : afe.currency;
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
                      afe.afeName,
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
                  if (afe.overBudget) const StatusTag(label: 'OVER AFE', tone: 'error'),
                  if (afe.conversionPending) const StatusTag(label: 'CONVERSION PENDING', tone: 'warning'),
                  if (afe.hasAnyReconciliation) const StatusTag(label: 'RECONCILED', tone: 'info'),
                ],
              ),
            ],
          ),
          const SizedBox(height: PilotSpace.sm),
          Wrap(
            spacing: PilotSpace.lg,
            runSpacing: PilotSpace.sm,
            children: <Widget>[
              MiniStat(label: 'Effective AFE', value: formatMoneyFull(afe.effectiveAfeAmount, afeCurrency)),
              MiniStat(
                label: 'Recorded',
                value: afe.actualAmount == null
                    ? unavailableFigure
                    : formatMoneyFull(afe.actualAmount, afeCurrency),
                caption: afe.actualAmount == null ? 'Excluded: ${afe.currency} position' : null,
              ),
              MiniStat(
                label: 'Balance',
                value: afe.afeBalance == null ? unavailableFigure : formatMoneyFull(afe.afeBalance, afeCurrency),
                tone: (afe.afeBalance != null && (double.tryParse(afe.afeBalance!) ?? 0) < 0)
                    ? 'error'
                    : 'neutral',
              ),
              MiniStat(label: 'Utilisation', value: formatPercent(afe.utilisationPercent)),
              MiniStat(label: 'Elapsed days', value: formatDays(afe.actualDays)),
            ],
          ),
        ],
      ),
    );
  }
}
