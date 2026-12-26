/// A chart with its scope caption, selected-point read-out and the accessible
/// data table that every chart in the pilot must offer.
library;

import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';
import '../../app/theme/design_tokens.dart';
import '../charts/chart_data_table.dart';
import '../charts/chart_models.dart';
import '../charts/slice_bars.dart';
import '../charts/trend_chart.dart';
import 'surface.dart';

class TrendChartPanel extends StatefulWidget {
  const TrendChartPanel({
    super.key,
    required this.title,
    required this.series,
    required this.valueAxisLabel,
    required this.caption,
    this.selectedIndex,
    this.onPointSelected,
    this.selectedDetail = '',
    this.tableColumns = const <TableColumnSpec>[],
    this.tableRows = const <TableRowSpec>[],
    this.emptyTitle = 'No recorded days in this scope',
    this.emptyMessage = 'Nothing was recorded for the selected filters, so there is no trend to plot.',
    this.height = 220,
  });

  final String title;
  final String caption;
  final ChartSeries series;
  final String valueAxisLabel;
  final int? selectedIndex;
  final ValueChanged<int>? onPointSelected;
  final String selectedDetail;
  final List<TableColumnSpec> tableColumns;
  final List<TableRowSpec> tableRows;
  final String emptyTitle;
  final String emptyMessage;
  final double height;

  @override
  State<TrendChartPanel> createState() => _TrendChartPanelState();
}

class _TrendChartPanelState extends State<TrendChartPanel> {
  bool _showTable = false;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final hasPoints = widget.series.points.isNotEmpty;
    return SectionCard(
      title: widget.title,
      subtitle: widget.caption,
      actions: TextButton.icon(
        onPressed: hasPoints
            ? () => setState(() => _showTable = !_showTable)
            : null,
        icon: Icon(_showTable ? Icons.show_chart : Icons.table_rows_outlined, size: 16),
        label: Text(_showTable ? 'Show chart' : 'Show data table'),
      ),
      child: !hasPoints
          ? Padding(
              padding: const EdgeInsets.symmetric(vertical: PilotSpace.lg),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    widget.emptyTitle,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: PilotSpace.xs),
                  Text(
                    widget.emptyMessage,
                    style: TextStyle(fontSize: PilotType.body, color: palette.muted, height: 1.4),
                  ),
                ],
              ),
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                if (_showTable)
                  ChartDataTable(
                    columns: widget.tableColumns.isEmpty
                        ? const <TableColumnSpec>[
                            TableColumnSpec('Period'),
                            TableColumnSpec('Value', numeric: true),
                          ]
                        : widget.tableColumns,
                    rows: widget.tableRows.isEmpty
                        ? widget.series.points
                            .map((ChartPoint point) => TableRowSpec(<String>[
                                  point.axisLabel,
                                  point.formatted,
                                ]))
                            .toList(growable: false)
                        : widget.tableRows,
                  )
                else ...<Widget>[
                  TrendChart(
                    series: widget.series,
                    valueAxisLabel: widget.valueAxisLabel,
                    height: widget.height,
                    selectedIndex: widget.selectedIndex,
                    onPointSelected: widget.onPointSelected,
                  ),
                  const SizedBox(height: PilotSpace.sm),
                  Text(
                    widget.selectedDetail.isEmpty
                        ? 'Tap the chart to read an exact value. The data table lists every point.'
                        : widget.selectedDetail,
                    style: TextStyle(fontSize: PilotType.meta, color: palette.muted, height: 1.4),
                  ),
                ],
              ],
            ),
    );
  }
}

class SliceChartPanel extends StatelessWidget {
  const SliceChartPanel({
    super.key,
    required this.title,
    required this.caption,
    required this.items,
    this.emptyMessage = 'No data for this cut of the ledger.',
    this.tableColumns = const <TableColumnSpec>[],
    this.tableRows = const <TableRowSpec>[],
  });

  final String title;
  final String caption;
  final List<SliceBarItem> items;
  final String emptyMessage;
  final List<TableColumnSpec> tableColumns;
  final List<TableRowSpec> tableRows;

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    return SectionCard(
      title: title,
      subtitle: caption,
      child: items.isEmpty
          ? Text(emptyMessage, style: TextStyle(fontSize: PilotType.body, color: palette.muted))
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                SliceBarList(items: items, emptyMessage: emptyMessage),
                if (tableRows.isNotEmpty) ...<Widget>[
                  const SizedBox(height: PilotSpace.md),
                  Theme(
                    data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
                    child: ExpansionTile(
                      tilePadding: EdgeInsets.zero,
                      childrenPadding: EdgeInsets.zero,
                      title: Text(
                        'Data table',
                        style: TextStyle(fontSize: PilotType.label, color: palette.accent),
                      ),
                      children: <Widget>[
                        ChartDataTable(columns: tableColumns, rows: tableRows),
                      ],
                    ),
                  ),
                ],
              ],
            ),
    );
  }
}
