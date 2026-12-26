/// Opening the filter sheet from any screen, with one set of rules.
library;

import 'package:flutter/material.dart';

import '../../../../app/app_scope.dart';
import '../../data/dashboard_models.dart';
import 'filter_sheet.dart';

Future<void> openFilterSheetFor(
  BuildContext context,
  DashboardFilterOptions options, {
  required bool draftsAllowed,
}) async {
  final scope = AppScope.read(context).filters;
  final result = await showFilterSheet(
    context,
    current: scope.value,
    options: options,
    draftsAllowed: draftsAllowed,
    draftsBlockedReason: 'Include Drafts needs read access to the daily cost register '
        '(daily-cost:read). Without it the API does not return draft sheets at all, so the '
        'switch is disabled rather than hidden.',
  );
  if (result != null) {
    scope.apply(result);
  }
}
