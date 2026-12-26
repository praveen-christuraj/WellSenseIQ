/// The well list: search by code or name, filter by rig and status, and open a
/// well by its stable identifier.
library;

import 'package:flutter/material.dart';

import '../../../app/app_scope.dart';
import '../../../app/nav_destinations.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/design_tokens.dart';
import '../../../core/format/money_format.dart';
import '../../../shared/layout/responsive.dart';
import '../../../shared/state/pilot_loader.dart';
import '../../../shared/widgets/kpi_card.dart';
import '../../../shared/widgets/state_views.dart';
import '../../../shared/widgets/surface.dart';
import '../../dashboard/data/dashboard_models.dart';
import '../../dashboard/presentation/widgets/filter_actions.dart';
import '../../dashboard/presentation/widgets/filter_sheet.dart';
import '../../dashboard/presentation/widgets/well_row_card.dart';
import 'well_detail_screen.dart';

class WellsScreen extends StatefulWidget {
  const WellsScreen({super.key, required this.onSelectDestination});

  final void Function(PilotDestination destination) onSelectDestination;

  @override
  State<WellsScreen> createState() => _WellsScreenState();
}

class _WellsScreenState extends State<WellsScreen> {
  final TextEditingController _search = TextEditingController();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final dependencies = AppScope.of(context);
    return ListenableBuilder(
      listenable: Listenable.merge(<Listenable>[dependencies.filters, _search]),
      builder: (BuildContext context, Widget? _) => PilotLoader<BusinessDashboard>(
        watch: dependencies.filters.revision,
        load: () => dependencies.api.fetchDashboard(dependencies.filters.value),
        builder: (BuildContext context, PilotSnapshot<BusinessDashboard> snapshot) =>
            _body(context, snapshot),
      ),
    );
  }

  Widget _body(BuildContext context, PilotSnapshot<BusinessDashboard> snapshot) {
    final dependencies = AppScope.of(context);
    final session = dependencies.session;
    final data = snapshot.data;
    final palette = PilotTheme.paletteOf(context);

    if (data == null && snapshot.failure != null) {
      return PilotPage(
        refreshIndicator: true,
        onRefresh: snapshot.reload,
        children: <Widget>[
          SectionCard(
            title: 'Wells',
            subtitle: 'The list could not be read',
            child: snapshot.failure!.isRestriction
                ? RestrictedPanel(
                    title: 'This account cannot read wells',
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
      return const PilotPage(children: <Widget>[LoadingPanel(label: 'Reading wells\u2026')]);
    }

    final dashboard = data;
    final currency = dashboard.effectiveCurrency;
    final filters = dependencies.filters.value;
    final query = _search.text.trim().toLowerCase();
    final rows = dashboard.wells
        .where((DashboardWellRow well) =>
            query.isEmpty ||
            well.wellCode.toLowerCase().contains(query) ||
            well.wellName.toLowerCase().contains(query))
        .toList(growable: false);

    return PilotPage(
      refreshIndicator: true,
      onRefresh: snapshot.reload,
      children: <Widget>[
        if (dashboard.synthetic) ...<Widget>[
          SyntheticBanner(fixtureId: dashboard.fixtureId),
          PilotGaps.sm,
        ],
        if (snapshot.isStale) ...<Widget>[
          StaleBanner(failure: snapshot.failure!, onRetry: snapshot.reload),
          PilotGaps.sm,
        ],
        ScopeSummaryBar(
          periodLabel: filters.periodLabel,
          currencyLabel: currency.isEmpty ? 'Workspace currency' : currency,
          draftLabel: filters.draftLabel,
          onTap: () => openFilterSheetFor(
            context,
            dashboard.filters,
            draftsAllowed: dashboard.capabilities.actuals && (session.user?.canReadActuals ?? false),
          ),
        ),
        PilotGaps.md,
        TextField(
          controller: _search,
          decoration: InputDecoration(
            labelText: 'Search wells',
            hintText: 'Well code or name',
            prefixIcon: const Icon(Icons.search, size: 20),
            suffixIcon: _search.text.isEmpty
                ? null
                : IconButton(
                    tooltip: 'Clear search',
                    icon: const Icon(Icons.close, size: 18),
                    onPressed: () => setState(_search.clear),
                  ),
          ),
        ),
        PilotGaps.sm,
        Wrap(
          spacing: PilotSpace.sm,
          runSpacing: PilotSpace.xs,
          children: <Widget>[
            ChoiceChip(
              label: const Text('All rigs'),
              selected: filters.rigId.isEmpty,
              onSelected: (_) => dependencies.filters.setRig(''),
            ),
            for (final rig in dashboard.filters.rigs)
              ChoiceChip(
                label: Text(rig.label),
                selected: filters.rigId == rig.id,
                onSelected: (bool selected) => dependencies.filters.setRig(selected ? rig.id : ''),
              ),
          ],
        ),
        PilotGaps.xs,
        Wrap(
          spacing: PilotSpace.sm,
          runSpacing: PilotSpace.xs,
          children: <Widget>[
            ChoiceChip(
              label: const Text('All statuses'),
              selected: filters.wellStatus.isEmpty,
              onSelected: (_) => dependencies.filters.setWellStatus(''),
            ),
            for (final status in wellStatusKeys)
              ChoiceChip(
                label: Text(wellStatusLabel(status)),
                selected: filters.wellStatus == status,
                onSelected: (bool selected) =>
                    dependencies.filters.setWellStatus(selected ? status : ''),
              ),
          ],
        ),
        PilotGaps.md,
        Row(
          children: <Widget>[
            Expanded(
              child: Text(
                '${formatCount(rows.length)} of ${formatCount(dashboard.wells.length)} well(s) in scope',
                style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
              ),
            ),
            if (filters.hasNarrowingFilters)
              TextButton(
                onPressed: dependencies.filters.clearNarrowing,
                child: const Text('Clear narrowing filters'),
              ),
          ],
        ),
        PilotGaps.sm,
        if (rows.isEmpty)
          SectionCard(
            title: 'No wells',
            child: EmptyPanel(
              title: 'Nothing matches',
              message: query.isEmpty
                  ? 'No well matches the rig and status filter. Widen the scope to see the rest of the workspace.'
                  : 'No well code or name contains "$query" in this scope.',
              icon: Icons.search_off_outlined,
              action: TextButton(
                onPressed: () {
                  setState(_search.clear);
                  dependencies.filters.clearNarrowing();
                },
                child: const Text('Reset the list'),
              ),
            ),
          )
        else
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              for (var index = 0; index < rows.length; index += 1) ...<Widget>[
                if (index > 0) const SizedBox(height: PilotSpace.sm),
                WellRowCard(
                  well: rows[index],
                  currency: currency,
                  showBudget: dashboard.capabilities.budget,
                  showActuals: dashboard.capabilities.actuals,
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (BuildContext routeContext) => WellDetailScreen(
                        wellId: rows[index].wellId,
                        wellCode: rows[index].wellCode,
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
        PilotGaps.lg,
      ],
    );
  }
}
