/// The signed-in identity, as `/api/v1/auth/me` reports it.
library;

import '../json/json_read.dart';

/// Capability keys the pilot navigation understands. The list is intentionally
/// short: only what stages A–C read.
class PermissionKeys {
  static const String rigWellRead = 'rig-well:read';
  static const String afeRead = 'afe:read';
  static const String dailyCostRead = 'daily-cost:read';
  static const String opsDashboardRead = 'ops-dashboard:read';
  static const String operationsDashboard = 'dashboard:operations';
  static const String opsReportRead = 'ops-report:read';
  static const String customReportsRead = 'custom-reports:read';

  /// Any of these opens the Business Dashboard (mirrors
  /// `ACCESS_KEYS` in `backend/app/services/business_dashboard.py`).
  static const List<String> dashboardAccess = <String>[rigWellRead, afeRead, dailyCostRead];
}

class SessionUser {
  const SessionUser({
    required this.id,
    required this.email,
    required this.fullName,
    required this.organizationName,
    required this.organizationSlug,
    required this.isOwner,
    required this.permissionKeys,
    this.mustChangePassword = false,
    this.passwordExpired = false,
    this.passwordDaysRemaining,
    this.roleNames = const <String>[],
  });

  final String id;
  final String email;
  final String fullName;
  final String organizationName;
  final String organizationSlug;
  final bool isOwner;
  final Set<String> permissionKeys;
  final bool mustChangePassword;
  final bool passwordExpired;
  final int? passwordDaysRemaining;
  final List<String> roleNames;

  factory SessionUser.fromJson(JsonMap json) {
    final roles = <String>[];
    for (final role in asJsonList(json['roles'])) {
      final map = asJsonMap(role);
      final name = readString(map, 'name');
      if (name.isNotEmpty) {
        roles.add(name);
      }
    }
    return SessionUser(
      id: readString(json, 'id'),
      email: readString(json, 'email'),
      fullName: readString(json, 'full_name'),
      organizationName: readString(json, 'organization_name'),
      organizationSlug: readString(json, 'organization_slug'),
      isOwner: readBool(json, 'is_owner'),
      permissionKeys: readStringList(json, 'permission_keys').toSet(),
      mustChangePassword: readBool(json, 'must_change_password'),
      passwordExpired: readBool(json, 'password_expired'),
      passwordDaysRemaining: readInt(json, 'password_days_remaining'),
      roleNames: roles,
    );
  }

  bool can(String key) => isOwner || permissionKeys.contains(key);

  bool get canReadDashboard => isOwner || PermissionKeys.dashboardAccess.any(can);

  /// True when the caller may read AFE money at all.
  bool get canReadBudget => can(PermissionKeys.afeRead);

  /// True when the caller may read the daily cost register (actuals, NPT/UPA).
  bool get canReadActuals => can(PermissionKeys.dailyCostRead);

  bool get canReadPlan => can(PermissionKeys.rigWellRead);

  bool get needsPasswordChange => mustChangePassword || passwordExpired;

  String get initials {
    final parts = fullName.trim().split(RegExp(r'\s+')).where((part) => part.isNotEmpty).toList();
    if (parts.isEmpty) {
      return email.isEmpty ? '?' : email.substring(0, 1).toUpperCase();
    }
    if (parts.length == 1) {
      return parts.first.substring(0, 1).toUpperCase();
    }
    return (parts.first.substring(0, 1) + parts.last.substring(0, 1)).toUpperCase();
  }
}
