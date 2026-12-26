/// The one filter surface: period, currency, rig, well, status and Include
/// Drafts. It edits a copy of the filter context and returns it only on Apply, so
/// a half-changed filter never reaches the API.
library;

import 'package:flutter/material.dart';

import '../../../../app/theme/app_theme.dart';
import '../../../../app/theme/design_tokens.dart';
import '../../../../core/filters/filter_context.dart';
import '../../../../core/time/iso_date.dart';
import '../../data/dashboard_models.dart';

const List<String> wellStatusKeys = <String>['active', 'final_review', 'upcoming', 'completed'];

String wellStatusLabel(String key) {
  switch (key) {
    case 'active':
      return 'Active';
    case 'final_review':
      return 'Final review';
    case 'upcoming':
      return 'Upcoming';
    case 'completed':
      return 'Completed';
    default:
      return key;
  }
}

Future<FilterContext?> showFilterSheet(
  BuildContext context, {
  required FilterContext current,
  required DashboardFilterOptions options,
  required bool draftsAllowed,
  required String draftsBlockedReason,
}) {
  return showModalBottomSheet<FilterContext>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    builder: (BuildContext sheetContext) => _FilterSheet(
      current: current,
      options: options,
      draftsAllowed: draftsAllowed,
      draftsBlockedReason: draftsBlockedReason,
    ),
  );
}

class _FilterSheet extends StatefulWidget {
  const _FilterSheet({
    required this.current,
    required this.options,
    required this.draftsAllowed,
    required this.draftsBlockedReason,
  });

  final FilterContext current;
  final DashboardFilterOptions options;
  final bool draftsAllowed;
  final String draftsBlockedReason;

  @override
  State<_FilterSheet> createState() => _FilterSheetState();
}

class _FilterSheetState extends State<_FilterSheet> {
  late FilterContext _draft;

  @override
  void initState() {
    super.initState();
    _draft = widget.current;
  }

  Future<void> _pickCustomRange() async {
    final now = DateTime.now();
    final initialFrom = _draft.from?.asDateTime ?? DateTime(now.year, 1, 1);
    final initialTo = _draft.to?.asDateTime ?? now;
    final picked = await showDateRangePicker(
      context: context,
      firstDate: DateTime(2000),
      lastDate: DateTime(now.year + 1, 12, 31),
      initialDateRange: DateTimeRange(start: initialFrom, end: initialTo),
      helpText: 'Cost dates for actuals and the daily trend',
    );
    if (picked == null) {
      return;
    }
    setState(() {
      _draft = _draft.withPeriod(
        PeriodPreset.custom,
        fromValue: IsoDate.fromDateTime(picked.start),
        toValue: IsoDate.fromDateTime(picked.end),
      );
    });
  }

  void _selectPreset(PeriodPreset preset) {
    if (preset == PeriodPreset.custom) {
      _pickCustomRange();
      return;
    }
    setState(() {
      _draft = _draft.withPeriod(preset);
    });
  }

  List<WellOption> get _wellChoices {
    if (_draft.rigId.isEmpty) {
      return widget.options.wells;
    }
    return widget.options.wells
        .where((WellOption well) => well.rigId == _draft.rigId)
        .toList(growable: false);
  }

  List<String> get _currencyChoices {
    final values = <String>{...widget.options.currencies};
    if (widget.options.defaultCurrency.isNotEmpty) {
      values.add(widget.options.defaultCurrency);
    }
    final list = values.toList()..sort();
    return list;
  }

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final bottomInset = MediaQuery.viewInsetsOf(context).bottom;
    return Padding(
      padding: EdgeInsets.only(bottom: bottomInset),
      child: DraggableScrollableSheet(
        expand: false,
        initialChildSize: 0.86,
        minChildSize: 0.5,
        maxChildSize: 0.96,
        builder: (BuildContext context, ScrollController controller) => Column(
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(
                PilotSpace.lg,
                PilotSpace.md,
                PilotSpace.sm,
                PilotSpace.sm,
              ),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text('Filters', style: Theme.of(context).textTheme.titleLarge),
                        Text(
                          'One scope for Home, the dashboard and every well you open.',
                          style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    onPressed: () => Navigator.of(context).pop(),
                    icon: const Icon(Icons.close),
                    tooltip: 'Close without applying',
                  ),
                ],
              ),
            ),
            Divider(color: palette.rule, height: 1),
            Expanded(
              child: ListView(
                controller: controller,
                padding: const EdgeInsets.fromLTRB(
                  PilotSpace.lg,
                  PilotSpace.md,
                  PilotSpace.lg,
                  PilotSpace.xl,
                ),
                children: <Widget>[
                  _label(context, 'Reporting period (applies to recorded actuals)'),
                  Wrap(
                    spacing: PilotSpace.sm,
                    runSpacing: PilotSpace.xs,
                    children: <Widget>[
                      for (final preset in <PeriodPreset>[
                        PeriodPreset.currentYear,
                        PeriodPreset.last30Days,
                        PeriodPreset.last90Days,
                        PeriodPreset.allCostDates,
                        PeriodPreset.custom,
                      ])
                        ChoiceChip(
                          label: Text(preset.label),
                          selected: _draft.preset == preset,
                          onSelected: (bool selected) {
                            if (selected) {
                              _selectPreset(preset);
                            }
                          },
                        ),
                    ],
                  ),
                  const SizedBox(height: PilotSpace.xs),
                  Text(
                    _draft.periodLabel,
                    style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
                  ),
                  const SizedBox(height: PilotSpace.lg),
                  _label(context, 'Currency'),
                  DropdownButtonFormField<String>(
                    value: _draft.currency,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      helperText: 'Empty means the workspace default currency.',
                    ),
                    items: <DropdownMenuItem<String>>[
                      DropdownMenuItem<String>(
                        value: '',
                        child: Text(
                          widget.options.defaultCurrency.isEmpty
                              ? 'Workspace default'
                              : 'Workspace default (${widget.options.defaultCurrency})',
                        ),
                      ),
                      for (final currency in _currencyChoices)
                        DropdownMenuItem<String>(value: currency, child: Text(currency)),
                    ],
                    onChanged: (String? value) {
                      setState(() => _draft = _draft.withCurrency(value ?? ''));
                    },
                  ),
                  const SizedBox(height: PilotSpace.lg),
                  _label(context, 'Rig'),
                  DropdownButtonFormField<String>(
                    value: _draft.rigId,
                    isExpanded: true,
                    items: <DropdownMenuItem<String>>[
                      const DropdownMenuItem<String>(value: '', child: Text('All rigs')),
                      for (final rig in widget.options.rigs)
                        DropdownMenuItem<String>(value: rig.id, child: Text(rig.label)),
                    ],
                    onChanged: (String? value) {
                      // Choosing a rig clears a well or AFE chosen under another one.
                      setState(() => _draft = _draft.withRig(value ?? ''));
                    },
                  ),
                  const SizedBox(height: PilotSpace.md),
                  _label(context, 'Well'),
                  DropdownButtonFormField<String>(
                    value: _wellChoices.any((WellOption well) => well.id == _draft.wellId)
                        ? _draft.wellId
                        : '',
                    isExpanded: true,
                    items: <DropdownMenuItem<String>>[
                      const DropdownMenuItem<String>(value: '', child: Text('All wells')),
                      for (final well in _wellChoices)
                        DropdownMenuItem<String>(
                          value: well.id,
                          child: Text('${well.code} \u00b7 ${well.name}'),
                        ),
                    ],
                    onChanged: (String? value) {
                      WellOption? chosen;
                      for (final well in _wellChoices) {
                        if (well.id == value) {
                          chosen = well;
                        }
                      }
                      setState(() {
                        _draft = _draft.withWell(value ?? '', wellRigId: chosen?.rigId);
                      });
                    },
                  ),
                  const SizedBox(height: PilotSpace.md),
                  _label(context, 'Well status'),
                  DropdownButtonFormField<String>(
                    value: _draft.wellStatus,
                    isExpanded: true,
                    items: <DropdownMenuItem<String>>[
                      const DropdownMenuItem<String>(value: '', child: Text('All statuses')),
                      for (final status in wellStatusKeys)
                        DropdownMenuItem<String>(
                          value: status,
                          child: Text(wellStatusLabel(status)),
                        ),
                    ],
                    onChanged: (String? value) {
                      setState(() => _draft = _draft.withWellStatus(value ?? ''));
                    },
                  ),
                  const SizedBox(height: PilotSpace.lg),
                  _label(context, 'Draft sheets'),
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    value: _draft.includeDrafts,
                    onChanged: widget.draftsAllowed
                        ? (bool value) => setState(() => _draft = _draft.withDrafts(value))
                        : null,
                    title: Text(
                      _draft.includeDrafts ? 'Draft sheets included' : 'Submitted sheets only',
                      style: TextStyle(fontSize: PilotType.label, color: palette.text),
                    ),
                    subtitle: Text(
                      widget.draftsAllowed
                          ? 'The web dashboard opens with drafts included; this pilot starts from '
                              'submitted figures so a management number is reproducible. Include '
                              'Drafts changes the figures for this scope only.'
                          : widget.draftsBlockedReason,
                      style: TextStyle(fontSize: PilotType.meta, color: palette.muted, height: 1.4),
                    ),
                  ),
                ],
              ),
            ),
            Divider(color: palette.rule, height: 1),
            Padding(
              padding: const EdgeInsets.all(PilotSpace.md),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () {
                        Navigator.of(context).pop(
                          FilterContext.initial(DateTime.now()),
                        );
                      },
                      child: const Text('Reset'),
                    ),
                  ),
                  const SizedBox(width: PilotSpace.md),
                  Expanded(
                    flex: 2,
                    child: FilledButton(
                      onPressed: () => Navigator.of(context).pop(_draft),
                      child: const Text('Apply filters'),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _label(BuildContext context, String text) => Padding(
        padding: const EdgeInsets.only(bottom: PilotSpace.xs),
        child: Text(
          text.toUpperCase(),
          style: TextStyle(
            fontSize: PilotType.micro,
            fontWeight: FontWeight.w700,
            letterSpacing: 0.5,
            color: PilotTheme.paletteOf(context).meta,
          ),
        ),
      );
}
