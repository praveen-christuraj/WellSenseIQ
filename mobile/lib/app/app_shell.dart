/// The signed-in frame: navigation, account controls, theme switch and sign-out.
///
/// Screens are built on first visit and then kept alive, so Back from a well
/// detail returns to the same filters, scroll position and selected chart point
/// (docs/mobile/README.md §03).
library;

import 'package:flutter/material.dart';

import '../core/auth/session_user.dart';
import '../core/time/timestamps.dart';
import '../core/http/api_client.dart';
import '../features/dashboard/presentation/dashboard_screen.dart';
import '../features/home/presentation/home_screen.dart';
import '../features/wells/presentation/well_list_screen.dart';
import '../shared/widgets/surface.dart';
import 'app_scope.dart';
import 'nav_destinations.dart';
import 'theme/app_theme.dart';
import 'theme/design_tokens.dart';

class AppShell extends StatefulWidget {
  const AppShell({super.key, required this.user});

  final SessionUser user;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  late final List<DestinationSpec> _destinations;
  final Map<int, Widget> _built = <int, Widget>{};
  int _index = 0;

  @override
  void initState() {
    super.initState();
    _destinations = PilotNavigation.forUser(widget.user);
  }

  void _select(PilotDestination destination) {
    final index = _destinations.indexWhere((DestinationSpec spec) => spec.id == destination);
    if (index >= 0 && index != _index) {
      setState(() => _index = index);
    }
  }

  Widget _screenFor(int index) {
    final spec = _destinations[index];
    return _built.putIfAbsent(index, () {
      switch (spec.id) {
        case PilotDestination.home:
          return HomeScreen(onSelectDestination: _select);
        case PilotDestination.dashboard:
          return DashboardScreen(onSelectDestination: _select);
        case PilotDestination.wells:
          return WellsScreen(onSelectDestination: _select);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final theme = PilotTheme.tonesOf(context);
    final isTablet = MediaQuery.sizeOf(context).width >= PilotBreakpoints.tablet;
    final body = IndexedStack(
      index: _index,
      children: <Widget>[
        for (var index = 0; index < _destinations.length; index += 1)
          index == _index || _built.containsKey(index) ? _screenFor(index) : const SizedBox.shrink(),
      ],
    );

    return Scaffold(
      appBar: AppBar(
        titleSpacing: PilotSpace.md,
        title: Row(
          children: <Widget>[
            Container(
              width: 26,
              height: 26,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: PilotBrand.shade600,
                borderRadius: BorderRadius.circular(PilotRadius.sm),
              ),
              child: const Text(
                'W',
                style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: Colors.white),
              ),
            ),
            const SizedBox(width: PilotSpace.sm),
            Flexible(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Text(
                    _destinations[_index].label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: PilotType.h3, fontWeight: FontWeight.w700),
                  ),
                  Text(
                    widget.user.organizationName.isEmpty
                        ? widget.user.organizationSlug
                        : widget.user.organizationName,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: PilotType.micro, color: palette.meta),
                  ),
                ],
              ),
            ),
          ],
        ),
        actions: <Widget>[
          if (AppScope.of(context).session.isFixture)
            Padding(
              padding: const EdgeInsets.only(right: PilotSpace.xs),
              child: Center(
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: PilotSpace.sm, vertical: 2),
                  decoration: BoxDecoration(
                    color: theme.info.background,
                    borderRadius: BorderRadius.circular(PilotRadius.pill),
                    border: Border.all(color: theme.info.border),
                  ),
                  child: Text(
                    'FIXTURE',
                    style: TextStyle(
                      fontSize: PilotType.micro,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.4,
                      color: theme.info.foreground,
                    ),
                  ),
                ),
              ),
            ),
          IconButton(
            tooltip: AppScope.of(context).settings.label,
            onPressed: () => AppScope.of(context).settings.cycle(),
            icon: Icon(
              switch (AppScope.of(context).settings.themeMode) {
                ThemeMode.light => Icons.light_mode_outlined,
                ThemeMode.dark => Icons.dark_mode_outlined,
                ThemeMode.system => Icons.brightness_auto_outlined,
              },
              size: 20,
            ),
          ),
          IconButton(
            tooltip: 'Account and sign out',
            onPressed: _showAccountSheet,
            icon: const Icon(Icons.account_circle_outlined, size: 24),
          ),
          const SizedBox(width: PilotSpace.xs),
        ],
      ),
      body: isTablet
          ? Row(
              children: <Widget>[
                NavigationRail(
                  selectedIndex: _index,
                  onDestinationSelected: (int index) => setState(() => _index = index),
                  labelType: NavigationRailLabelType.all,
                  destinations: <NavigationRailDestination>[
                    for (final spec in _destinations)
                      NavigationRailDestination(
                        icon: Icon(spec.icon, size: 20),
                        selectedIcon: Icon(spec.selectedIcon, size: 20),
                        label: Text(spec.label),
                      ),
                  ],
                ),
                Expanded(child: body),
              ],
            )
          : body,
      bottomNavigationBar: isTablet || _destinations.length < 2
          ? null
          : NavigationBar(
              selectedIndex: _index,
              onDestinationSelected: (int index) => setState(() => _index = index),
              destinations: <NavigationDestination>[
                for (final spec in _destinations)
                  NavigationDestination(
                    icon: Icon(spec.icon, size: 22),
                    selectedIcon: Icon(spec.selectedIcon, size: 22),
                    label: spec.label,
                  ),
              ],
            ),
    );
  }

  Future<void> _showAccountSheet() async {
    final dependencies = AppScope.of(context);
    final session = dependencies.session;
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (BuildContext sheetContext) {
        final palette = PilotTheme.paletteOf(sheetContext);
        return SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(
              PilotSpace.lg,
              PilotSpace.sm,
              PilotSpace.lg,
              PilotSpace.xl,
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text('Account', style: Theme.of(sheetContext).textTheme.titleLarge),
                PilotGaps.sm,
                Row(
                  children: <Widget>[
                    CircleAvatar(
                      radius: 20,
                      backgroundColor: palette.selection,
                      child: Text(
                        widget.user.initials,
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          color: palette.accent,
                        ),
                      ),
                    ),
                    const SizedBox(width: PilotSpace.md),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            widget.user.fullName.isEmpty ? widget.user.email : widget.user.fullName,
                            style: TextStyle(
                              fontSize: PilotType.label,
                              fontWeight: FontWeight.w700,
                              color: palette.text,
                            ),
                          ),
                          Text(
                            widget.user.email,
                            style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                PilotGaps.md,
                PlainPanel(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      LabelValue(
                        label: 'Workspace',
                        value: widget.user.organizationName.isEmpty
                            ? widget.user.organizationSlug
                            : widget.user.organizationName,
                        caption: 'Slug: ${widget.user.organizationSlug}',
                      ),
                      PilotGaps.sm,
                      LabelValue(
                        label: 'Roles',
                        value: widget.user.roleNames.isEmpty ? 'No role' : widget.user.roleNames.join(', '),
                        caption: widget.user.isOwner
                            ? 'Workspace owner (still read-only in this pilot)'
                            : 'Permissions: ${widget.user.permissionKeys.length}',
                      ),
                      PilotGaps.sm,
                      LabelValue(
                        label: 'Data source',
                        value: session.dataSourceLabel,
                        caption: 'Build: ${dependencies.config.buildLabel}',
                      ),
                      if (session.signedInAt != null) ...<Widget>[
                        PilotGaps.sm,
                        LabelValue(
                          label: 'Session started',
                          value: formatFetchTime(session.signedInAt!),
                          caption: 'Access tokens are kept in memory only',
                        ),
                      ],
                    ],
                  ),
                ),
                PilotGaps.md,
                const MetaLine(
                  text: 'This pilot cannot create, change or approve anything. Every button that '
                      'would do so lives in the web application; the server enforces the same rule.',
                ),
                PilotGaps.lg,
                SizedBox(
                  width: double.infinity,
                  child: OutlinedButton.icon(
                    onPressed: () async {
                      Navigator.of(sheetContext).pop();
                      await _confirmSignOut();
                    },
                    icon: const Icon(Icons.logout, size: 18),
                    label: const Text('Sign out'),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Future<void> _confirmSignOut() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (BuildContext dialogContext) => AlertDialog(
        title: const Text('Sign out?'),
        content: const Text(
          'The access token is discarded and the encrypted refresh credential is removed from this '
          'device. If the device is offline, the server session cannot be revoked and this screen '
          'will say so.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Stay signed in'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Sign out'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) {
      return;
    }
    final outcome = await AppScope.read(context).session.signOut();
    if (!mounted) {
      return;
    }
    if (outcome.message.isNotEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(outcome.message)));
    }
  }
}
