/// The accessible tabular equivalent of a chart: exact numbers, no pixels.
library;

import 'dart:ui' show FontFeature;

import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';
import '../../app/theme/design_tokens.dart';

@immutable
class TableColumnSpec {
  const TableColumnSpec(this.label, {this.numeric = false, this.flex = 2});

  final String label;
  final bool numeric;
  final int flex;
}

@immutable
class TableRowSpec {
  const TableRowSpec(this.cells);

  final List<String> cells;
}

class ChartDataTable extends StatelessWidget {
  const ChartDataTable({
    super.key,
    required this.columns,
    required this.rows,
    this.caption,
    this.maxHeight = 320,
  });

  final List<TableColumnSpec> columns;
  final List<TableRowSpec> rows;
  final String? caption;
  final double maxHeight;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    if (rows.isEmpty) {
      return Text(
        'No rows to list.',
        style: TextStyle(fontSize: PilotType.body, color: palette.muted),
      );
    }
    return ConstrainedBox(
      constraints: BoxConstraints(maxHeight: maxHeight),
      child: SingleChildScrollView(
        child: Table(
          defaultColumnWidth: const FlexColumnWidth(),
          border: TableBorder(
            horizontalInside: BorderSide(color: palette.rule),
          ),
          children: <TableRow>[
            TableRow(
              decoration: BoxDecoration(color: palette.sunken),
              children: <Widget>[
                for (final column in columns)
                  Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: PilotSpace.sm,
                      vertical: PilotSpace.xs,
                    ),
                    child: Text(
                      column.label.toUpperCase(),
                      textAlign: column.numeric ? TextAlign.right : TextAlign.left,
                      style: TextStyle(
                        fontSize: PilotType.micro,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.4,
                        color: palette.meta,
                      ),
                    ),
                  ),
              ],
            ),
            for (final row in rows)
              TableRow(
                children: <Widget>[
                  for (var index = 0; index < columns.length; index += 1)
                    Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: PilotSpace.sm,
                        vertical: PilotSpace.xs,
                      ),
                      child: Text(
                        index < row.cells.length ? row.cells[index] : '',
                        textAlign: columns[index].numeric ? TextAlign.right : TextAlign.left,
                        style: TextStyle(
                          fontSize: PilotType.meta,
                          color: palette.text,
                          fontFeatures: columns[index].numeric
                              ? const <FontFeature>[FontFeature.tabularFigures()]
                              : null,
                        ),
                      ),
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}
