/// Home: the first screen a manager sees.
///
/// It answers "which wells are behind plan or over budget" with the API's own
/// figures, states the scope the numbers belong to, and opens the dashboard, the
/// well list or a well.
library;

import 'package:flutter/material.dart';

import '../../../app/app_scope.dart';
import '../../../app/nav_destinations.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/design_tokens.dart';
import '../../../core/auth/session_user.dart';
import '../../../core/format/money_format.dart';
import '../../../core/time/timestamps.dart';
import '../../../shared/layout/responsive.dart';
import '../../../shared/state/pilot_loader.dart';
import '../../../shared/widgets/kpi_card.dart';
import '../../../shared/widgets/state_views.dart';
import '../../../shared/widgets/surface.dart';
import '../../dashboard/data/dashboard_models.dart';
import '../../dashboard/presentation/widgets/filter_actions.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.onSelectDestination});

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
            _HomeBody(snapshot: snapshot, onSelectDestination: onSelectDestination),
      ),
    );
  }
}

class _HomeBody extends StatelessWidget {
  const _HomeBody({required this.snapshot, required this.onSelectDestination});

  final PilotSnapshot<BusinessDashboard> snapshot;
  final void Function(PilotDestination destination) onSelectDestination;

  @override
  Widget build(BuildContext context) {
    final dependencies = AppScope.of(context);
    final session = dependencies.session;
    final user = session.user;
    final data = snapshot.data;
    final palette = PilotTheme.paletteOf(context);

    if (data == null && snapshot.failure != null) {
      return PilotPage(
        refreshIndicator: true,
        onRefresh: snapshot.reload,
        children: <Widget>[
          if (snapshot.failure!.isRestriction)
            RestrictedPanel(
              title: 'The Business Dashboard is not available to this account',
              message: snapshot.failure!.message,
            )
          else
            SectionCard(
              title: 'Workspace overview',
              subtitle: 'Home could not be read',
              child: FailurePanel(
                failure: snapshot.failure!,
                onRetry: snapshot.reload,
                onSignOut: () => session.signOut(),
              ),
            ),
        ],
      );
    }

    if (data == null) {
      return const PilotPage(
        children: <Widget>[
          LoadingPanel(label: 'Reading your workspace\u2026'),
        ],
      );
    }

    final dashboard = data;
    final currency = dashboard.effectiveCurrency;
    final capabilities = dashboard.capabilities;
    final kpis = dashboard.kpis;
    final columns = Responsive.kpiColumns(context, maximum: 4);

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
        if (session.notice.isNotEmpty) ...<Widget>[
          AlertCard(severity: 'info', title: 'Session note', detail: session.notice),
          PilotGaps.sm,
        ],
        _greeting(context, user),
        PilotGaps.md,
        ScopeSummaryBar(
          periodLabel: dependencies.filters.value.periodLabel,
          currencyLabel: currency.isEmpty ? 'Workspace currency' : currency,
          draftLabel: dependencies.filters.value.draftLabel,
          freshnessLabel: dashboard.generatedAt.isEmpty
              ? (snapshot.fetchedAt == null
                  ? 'Fetched just now'
                  : 'Fetched ${formatFetchTime(snapshot.fetchedAt!)}')
              : 'API timestamp ${formatApiTimestamp(dashboard.generatedAt)}'
                  '\u2003fetched ${snapshot.fetchedAt == null ? '' : formatFetchTime(snapshot.fetchedAt!)}',
          onTap: () => openFilterSheetFor(
            context,
            dashboard.filters,
            draftsAllowed: capabilities.actuals && (session.user?.canReadActuals ?? false),
          ),
        ),
        PilotGaps.md,
        AdaptiveGrid(
          columns: columns,
          minItemWidth: 150,
          children: <Widget>[
            KpiCard(
              label: 'Active wells',
              value: formatCount(kpis.activeWells),
              caption: 'of ${formatCount(kpis.wells)} wells in scope',
              restricted: !capabilities.plan,
              restrictedNote: 'Needs rig-well:read',
              onTap: () => onSelectDestination(PilotDestination.wells),
              tapHint: 'Open the well list',
            ),
            KpiCard(
              label: 'Effective AFE',
              value: formatMoneyKpi(kpis.effectiveAfeAmount, currency),
              caption: 'estimate plus approved adjustments',
              restricted: !capabilities.budget,
              restrictedNote: 'Needs afe:read',
              onTap: () => onSelectDestination(PilotDestination.dashboard),
              tapHint: 'Open the dashboard',
            ),
            KpiCard(
              label: 'Recorded cost',
              value: formatMoneyKpi(kpis.actualAmount, currency),
              caption: kpis.rawActualAmount != null && kpis.rawActualAmount != kpis.actualAmount
                  ? 'reconciled; raw ${formatMoneyKpi(kpis.rawActualAmount, currency)}'
                  : 'submitted daily cost sheets',
              restricted: !capabilities.actuals,
              restrictedNote: 'Needs daily-cost:read',
              onTap: () => onSelectDestination(PilotDestination.dashboard),
              tapHint: 'See the trend',
            ),
            KpiCard(
              label: 'AFE balance',
              value: formatMoneyKpi(kpis.afeBalance, currency),
              caption: 'effective AFE less recorded cost',
              tone: _toneForBalance(kpis.afeBalance),
              restricted: !capabilities.budget || !capabilities.actuals,
              restrictedNote: 'Needs afe:read and daily-cost:read',
            ),
            KpiCard(
              label: 'Planned days',
              value: formatDays(kpis.plannedDays),
              caption: 'well configuration, not date-bound',
              restricted: !capabilities.plan,
              restrictedNote: 'Needs rig-well:read',
            ),
            KpiCard(
              label: 'Elapsed days',
              value: formatDays(kpis.actualDays),
              caption: kpis.actualDaysBasis.isEmpty
                  ? 'recorded cost dates: ${formatCount(kpis.recordedDays)}'
                  : 'basis: ${kpis.actualDaysBasis} \u00b7 ${formatCount(kpis.recordedDays)} recorded',
              restricted: !capabilities.actuals,
              restrictedNote: 'Needs daily-cost:read',
            ),
            KpiCard(
              label: 'Day variance',
              value: '${formatSignedDecimal(kpis.dayVariance)} d',
              caption: 'positive means behind plan',
              tone: _toneForVariance(kpis.dayVariance),
              restricted: !capabilities.plan || !capabilities.actuals,
              restrictedNote: 'Needs plan and actuals',
            ),
            KpiCard(
              label: 'NPT / UPA days',
              value: '${formatDays(kpis.nptDays, digits: 2)} / ${formatDays(kpis.upaDays, digits: 2)}',
              caption: 'non-productive and unplanned time',
              restricted: !capabilities.actuals,
              restrictedNote: 'Needs daily-cost:read',
            ),
            KpiCard(
              label: 'Wells over AFE',
              value: formatCount(kpis.overBudgetWells),
              caption: 'recorded cost above the effective AFE',
              tone: (kpis.overBudgetWells > 0) ? 'error' : 'neutral',
              restricted: !capabilities.budget || !capabilities.actuals,
              restrictedNote: 'Needs afe:read and daily-cost:read',
              onTap: (kpis.overBudgetWells > 0)
                  ? () => onSelectDestination(PilotDestination.wells)
                  : null,
              tapHint: 'Review the wells',
            ),
            KpiCard(
              label: 'Utilisation',
              value: formatPercent(kpis.utilisationPercent),
              caption: 'recorded cost as a share of the effective AFE',
              restricted: !capabilities.budget || !capabilities.actuals,
              restrictedNote: 'Needs afe:read and daily-cost:read',
            ),
          ],
        ),
        PilotGaps.md,
        if (dashboard.alerts.isNotEmpty)
          SectionCard(
            title: 'Alerts and caveats',
            subtitle: 'Returned by the API for this exact scope',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                for (var index = 0; index < dashboard.alerts.length; index += 1) ...<Widget>[
                  if (index > 0) const SizedBox(height: PilotSpace.sm),
                  AlertCard(
                    severity: dashboard.alerts[index].severity,
                    title: dashboard.alerts[index].title,
                    detail: dashboard.alerts[index].detail,
                  ),
                ],
              ],
            ),
          ),
        PilotGaps.md,
        SectionCard(
          title: 'Where these numbers come from',
          subtitle: 'Nothing on this screen is calculated on the phone',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              _FactRow(
                label: 'Data source',
                value: session.dataSourceLabel,
              ),
              const SizedBox(height: PilotSpace.sm),
              _FactRow(
                label: 'Capabilities returned',
                value: <String>[
                  if (capabilities.plan) 'plan',
                  if (capabilities.budget) 'budget',
                  if (capabilities.actuals) 'actuals',
                ].join(' \u00b7 '),
              ),
              const SizedBox(height: PilotSpace.sm),
              _FactRow(
                label: 'Draft basis',
                value: dashboard.includeDraft ? 'Draft sheets included' : 'Submitted sheets only',
              ),
              if (dashboard.excludedAfeCount > 0) ...<Widget>[
                const SizedBox(height: PilotSpace.sm),
                _FactRow(
                  label: 'Excluded from the roll-up',
                  value: '${formatCount(dashboard.excludedAfeCount)} AFE(s) held in another '
                      'currency than $currency',
                ),
              ],
              if (dashboard.conversionPendingAfes > 0) ...<Widget>[
                const SizedBox(height: PilotSpace.sm),
                _FactRow(
                  label: 'Conversion pending',
                  value: '${formatCount(dashboard.conversionPendingAfes)} AFE(s)',
                ),
              ],
              const SizedBox(height: PilotSpace.sm),
              Text(
                'Figures are the API response values displayed unchanged. The app never adds, '
                're-prices or reconciles a business total.',
                style: TextStyle(fontSize: PilotType.meta, color: palette.muted, height: 1.45),
              ),
            ],
          ),
        ),
        PilotGaps.md,
        Wrap(
          spacing: PilotSpace.sm,
          runSpacing: PilotSpace.sm,
          children: <Widget>[
            FilledButton.icon(
              onPressed: () => onSelectDestination(PilotDestination.dashboard),
              icon: const Icon(Icons.insights, size: 18),
              label: const Text('Open business dashboard'),
            ),
            OutlinedButton.icon(
              onPressed: () => onSelectDestination(PilotDestination.wells),
              icon: const Icon(Icons.list_alt, size: 18),
              label: const Text('Browse wells'),
            ),
          ],
        ),
        PilotGaps.lg,
      ],
    );
  }

  Widget _greeting(BuildContext context, SessionUser? user) {
    final palette = PilotTheme.paletteOf(context);
    final name = user == null || user.fullName.isEmpty ? 'there' : user.fullName.split(' ').first;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          'Hello, $name',
          style: TextStyle(
            fontSize: PilotType.h1,
            fontWeight: FontWeight.w700,
            color: palette.text,
          ),
        ),
        Text(
          user == null
              ? 'Read-only pilot'
              : '${user.roleNames.isEmpty ? 'No role' : user.roleNames.join(', ')} \u00b7 read-only pilot',
          style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
        ),
      ],
    );
  }

  static String _toneForBalance(String? balance) {
    final value = balance == null ? null : double.tryParse(balance);
    if (value == null) {
      return 'neutral';
    }
    return value < 0 ? 'error' : 'neutral';
  }

  static String _toneForVariance(String? variance) {
    final value = variance == null ? null : double.tryParse(variance);
    if (value == null) {
      return 'neutral';
    }
    return value > 0 ? 'warning' : 'neutral';
  }
}

class _FactRow extends StatelessWidget {
  const _FactRow({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        SizedBox(
          width: 130,
          child: Text(
            label,
            style: TextStyle(
              fontSize: PilotType.micro,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.4,
              color: palette.meta,
            ),
          ),
        ),
        Expanded(
          child: Text(
            value,
            style: TextStyle(fontSize: PilotType.body, color: palette.text, height: 1.4),
          ),
        ),
      ],
    );
  }
}
