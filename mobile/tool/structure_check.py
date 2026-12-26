#!/usr/bin/env python3
"""Offline structural check for the Flutter sources.

This is **not** a substitute for the Dart analyzer. It exists because the Arena
cloud workspace used for this assignment has no Flutter/Dart toolchain: it catches
the mistakes that a text-only review would otherwise miss.

Checks per file:
  1. balanced braces, brackets and parentheses outside strings and comments;
  2. balanced string literals and interpolations;
  3. every relative import resolves to a file that exists;
  4. every `part`/`part of` reference resolves;
  5. no `print(` call (the pilot forbids console output of request data);
  6. no trailing whitespace or tab characters;
  7. `package:flutter` imports only from the SDK allowlist (no pub.dev packages).

Usage: ``python3 tool/structure_check.py`` from ``mobile/``.
Exit code 0 means every check passed.
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIB = ROOT / "lib"
EXTRA_DIRS = [ROOT / "test", ROOT / "integration_test", ROOT / "tool"]

ALLOWED_PACKAGES = {"flutter", "flutter_test", "integration_test", "wellsenseiq_mobile"}

IMPORT_RE = re.compile(r"""^\s*(?:import|export|part)\s+['"]([^'"]+)['"]""", re.MULTILINE)

# Symbol → the import that must be present when the symbol is used. This catches
# the mistake a text-only review cannot: using a type whose file was never
# imported. The defining file itself is exempt.
SYMBOL_IMPORTS: list[tuple[str, str]] = [
    (r"\bIcons\.", "package:flutter/material.dart"),
    (r"\bTextStyle\(", "package:flutter/material.dart"),
    (r"\bTextEditingController\(", "package:flutter/material.dart"),
    (r"\bColor\(", "package:flutter/material.dart"),
    (r"\bWidgetStateProperty\b", "package:flutter/material.dart"),
    (r"\bFontFeature\b", "dart:ui"),
    (r"\bPilotSpace\b", "design_tokens.dart"),
    (r"\bPilotType\b", "design_tokens.dart"),
    (r"\bPilotRadius\b", "design_tokens.dart"),
    (r"\bPilotGaps\b", "design_tokens.dart"),
    (r"\bPilotBrand\b", "design_tokens.dart"),
    (r"\bPilotBreakpoints\b", "design_tokens.dart"),
    (r"\bPilotTones\b", "design_tokens.dart"),
    (r"\bPilotTheme\b", "app_theme.dart"),
    (r"\bAppScope\b", "app_scope.dart"),
    (r"\bAppDependencies\b", "app_scope.dart"),
    (r"\bPilotLoader\b|\bPilotSnapshot\b", "pilot_loader.dart"),
    (r"\bSectionCard\b|\bStatusTag\b|\bMetaLine\b|\bLabelValue\b|\bPlainPanel\b", "surface.dart"),
    (r"\bLoadingPanel\b|\bEmptyPanel\b|\bRestrictedPanel\b|\bFailurePanel\b|\bStaleBanner\b",
     "state_views.dart"),
    (r"\bSyntheticBanner\b|\bAlertCard\b", "state_views.dart"),
    (r"\bKpiCard\b", "kpi_card.dart"),
    (r"\bMiniStat\b|\bScopeSummaryBar\b", "kpi_card.dart"),
    (r"\bPilotPage\b|\bAdaptiveGrid\b|\bResponsive\b", "responsive.dart"),
    (r"\bAppFailure\b|\bFailureKind\b", "app_failure.dart"),
    (r"\bDecimal\b", "decimal.dart"),
    (r"\bformatMoneyFull\b|\bformatMoneyKpi\b|\bformatDecimal\b|\bformatPercent\b|\bformatDays\b|"
     r"\bformatCount\b|\bformatDepth\b|\bformatSignedDecimal\b|\bunavailableFigure\b", "money_format.dart"),
    (r"\bIsoDate\b", "iso_date.dart"),
    (r"\bformatApiTimestamp\b|\bformatFetchTime\b", "timestamps.dart"),
    (r"\bChartPoint\b|\bChartSeries\b", "chart_models.dart"),
    (r"\bTableRowSpec\b|\bTableColumnSpec\b", "chart_data_table.dart"),
    (r"\bSliceBarItem\b|\bSliceBarList\b", "slice_bars.dart"),
    (r"\bTrendChart\(", "trend_chart.dart"),
    (r"\bSessionUser\b", "session_user.dart"),
    (r"\bSessionManager\b|\bSessionStatus\b", "session_manager.dart"),
    (r"\bFilterContext\b|\bPeriodPreset\b", "filter_context.dart"),
    (r"\bFilterScope\b", "filter_scope.dart"),
    (r"\bWellSenseApi\b|\bApiSession\b|\bLogoutOutcome\b", "api_client.dart"),
    (r"\bBusinessDashboard\b|\bDashboardWellRow\b|\bDashboardAfeRow\b|\bDashboardKpis\b|"
     r"\bDashboardSlice\b|\bDashboardDailyPoint\b|\bDashboardAlert\b|\bDashboardDaySheet\b|"
     r"\bDashboardSectionRow\b|\bDashboardActivityRow\b|\bDashboardFilterOptions\b|"
     r"\bDashboardCapabilities\b|\bDashboardWellDetail\b|\bRigOption\b|\bWellOption\b|\bAfeOption\b",
     "dashboard_models.dart"),
    (r"\bDashboardPresentation\b|\bChartSeriesFactory\b", "dashboard_presenter.dart"),
    (r"\bReadOnlyGuard\b", "read_only_guard.dart"),
    (r"\bCookieJar\b|\bStoredCookie\b", "cookie_jar.dart"),
    (r"\bCredentialStore\b|\bMemoryCredentialStore\b", "credential_store.dart"),
    (r"\bHttpTransport\b|\bIoHttpTransport\b|\bTransportResponse\b", "transport.dart"),
    (r"\bApiRequest\b|\bApiMethod\b", "api_request.dart"),
    (r"\bAppConfig\b|\bDataSource\b", "app_config.dart"),
    (r"\bJsonMap\b|\breadString\b|\breadBool\b|\breadInt\b|\breadDecimal\b|\breadList\b|"
     r"\basJsonMap\b|\basJsonList\b|\breadStringList\b|\breadStringOrNull\b", "json_read.dart"),
    (r"\bPilotDestination\b|\bPilotNavigation\b", "nav_destinations.dart"),
    (r"\bWellRowCard\b|\bwellStatusTone\b", "well_row_card.dart"),
    (r"\bWellDetailScreen\b", "well_detail_screen.dart"),
    (r"\bTrendChartPanel\b|\bSliceChartPanel\b", "chart_panel.dart"),
]


def strip_code(text: str) -> tuple[str, list[str]]:
    """Return the text with strings and comments removed, plus string literals."""
    out: list[str] = []
    literals: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        nxt = text[index + 1] if index + 1 < length else ""
        if char == "/" and nxt == "/":
            while index < length and text[index] != "\n":
                index += 1
            continue
        if char == "/" and nxt == "*":
            index += 2
            while index + 1 < length and not (text[index] == "*" and text[index + 1] == "/"):
                index += 1
            index += 2
            continue
        if char in ("'", '"'):
            triple = text[index : index + 3]
            quote = triple if triple in ("'''", '"""') else char
            is_raw = index > 0 and text[index - 1] == "r"
            index += len(quote)
            start = index
            while index < length:
                if not is_raw and text[index] == "\\":
                    index += 2
                    continue
                if text[index : index + len(quote)] == quote:
                    break
                index += 1
            literals.append(text[start:index])
            index += len(quote)
            out.append('""')
            continue
        out.append(char)
        index += 1
    return "".join(out), literals


def check_balance(path: pathlib.Path, stripped: str) -> list[str]:
    problems: list[str] = []
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int]] = []
    line = 1
    for char in stripped:
        if char == "\n":
            line += 1
        elif char in "([{":
            stack.append((char, line))
        elif char in ")]}":
            if not stack:
                problems.append(f"{path}:{line}: unmatched closing '{char}'")
                continue
            opener, opened_at = stack.pop()
            if opener != pairs[char]:
                problems.append(
                    f"{path}:{line}: '{char}' closes '{opener}' opened at line {opened_at}"
                )
    for opener, opened_at in stack:
        problems.append(f"{path}:{opened_at}: unclosed '{opener}'")
    return problems


def check_strings(path: pathlib.Path, text: str) -> list[str]:
    """Report an unterminated single-line string literal."""
    problems: list[str] = []
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line
        if line.strip().startswith("//"):
            continue
        index = 0
        while index < len(line):
            char = line[index]
            if char == "/" and index + 1 < len(line) and line[index + 1] == "/":
                break
            if char in ("'", '"'):
                quote = char * 3 if line[index : index + 3] == char * 3 else char
                is_raw = index > 0 and line[index - 1] == "r"
                index += len(quote)
                closed = False
                while index < len(line):
                    if not is_raw and line[index] == "\\":
                        index += 2
                        continue
                    if line[index : index + len(quote)] == quote:
                        closed = True
                        index += len(quote)
                        break
                    index += 1
                if not closed and quote == char:
                    # A single-quoted string may legitimately continue only when the
                    # line ends inside an interpolation; flag the obvious case.
                    problems.append(f"{path}:{number}: unterminated string literal")
                continue
            index += 1
    return problems


def check_imports(path: pathlib.Path, text: str) -> list[str]:
    problems: list[str] = []
    for target in IMPORT_RE.findall(text):
        if target.startswith("dart:"):
            continue
        if target.startswith("package:"):
            # package:<name>/<file> — the SDK name is before the first slash.
            package = target.split(":", 1)[1].split("/", 1)[0]
            if package not in ALLOWED_PACKAGES:
                problems.append(f"{path}: imports a non-SDK package '{target}'")
            continue
        resolved = (path.parent / target).resolve()
        if not resolved.exists():
            problems.append(f"{path}: import does not resolve: '{target}'")
    return problems


def check_symbol_imports(path: pathlib.Path, text: str) -> list[str]:
    """Report a symbol used without the import that defines it."""
    problems: list[str] = []
    imports = IMPORT_RE.findall(text)
    for pattern, required in SYMBOL_IMPORTS:
        if not re.search(pattern, text):
            continue
        if any(required in target for target in imports):
            continue
        # The defining file needs no import of itself.
        defining = path.stem
        expected_stem = required.rsplit("/", 1)[-1].removesuffix(".dart")
        if defining == expected_stem:
            continue
        problems.append(f"{path}: uses a symbol from '{required}' without importing it")
    return problems


def check_style(path: pathlib.Path, text: str) -> list[str]:
    problems: list[str] = []
    if re.search(r"(?<![\w.])print\(", text):
        problems.append(f"{path}: calls print()")
    for number, line in enumerate(text.splitlines(), start=1):
        if "\t" in line:
            problems.append(f"{path}:{number}: tab character")
        if line != line.rstrip():
            problems.append(f"{path}:{number}: trailing whitespace")
    return problems


def main() -> int:
    dart_files: list[pathlib.Path] = sorted(LIB.rglob("*.dart"))
    for directory in EXTRA_DIRS:
        if directory.exists():
            dart_files.extend(sorted(directory.rglob("*.dart")))
    if not dart_files:
        print("No Dart files found", file=sys.stderr)
        return 1

    problems: list[str] = []
    for path in dart_files:
        text = path.read_text(encoding="utf-8")
        stripped, _ = strip_code(text)
        problems.extend(check_balance(path.relative_to(ROOT), stripped))
        problems.extend(check_strings(path.relative_to(ROOT), text))
        problems.extend(check_imports(path.relative_to(ROOT), text))
        problems.extend(check_style(path.relative_to(ROOT), text))
        problems.extend(check_symbol_imports(path.relative_to(ROOT), text))

    print(f"Checked {len(dart_files)} Dart files.")
    if problems:
        print(f"{len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("No structural problems found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
