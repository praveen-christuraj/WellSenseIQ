"""The live, tenant-safe catalogue the Report Builder designs against.

The catalogue is discovered from the real database (never a hand-written list),
reuses the Database Browser's tenancy resolution and secret-column filter, and
adds what a report designer needs: readable names, coarse value types, and one
declared foreign-key hop so a line table can show its parent's facts (for
example ``daily_cost_service_lines`` → ``daily_cost_entries.cost_date``).

Only catalogue-approved columns can ever appear in a report; validation re-runs
against the live catalogue on every save and every run, so a hand-crafted
definition cannot reach a password column or invent SQL.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import Boolean, Column, Date, DateTime, Float, Integer, Numeric, Table, Time, and_, false, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.services.database_browser import browsable_tables, column_kind, module_group

# More than this many joins in one report is a design smell, not a requirement.
MAX_RELATIONS = 8
# Keeps the per-table catalogue payload readable in the builder.
MAX_RELATED_COLUMNS = 60
MAX_TABLES = 200

SPECIAL_WORDS = {
    "id": "ID", "usd": "USD", "afe": "AFE", "npt": "NPT", "upa": "UPA", "uom": "UOM",
    "lih": "LIH", "ndt": "NDT", "po": "PO", "so": "SO", "rig": "Rig", "well": "Well",
    "api": "API", "fx": "FX", "gsv": "GSV", "nsv": "NSV",
}


def humanize(name: str) -> str:
    """`daily_cost_total_usd` → `Daily Cost Total USD`."""
    if not name:
        return ""
    words = [word for word in re.split(r"[_\s]+", name) if word]
    return " ".join(SPECIAL_WORDS.get(word.lower(), word.capitalize()) for word in words)


def table_label(name: str) -> str:
    """`daily_cost_service_lines` → `Daily Cost Service Lines`."""
    return humanize(name)


def column_label(name: str, *, prefix: str = "") -> str:
    label = humanize(name)
    return f"{prefix} {label}".strip() if prefix else label


def value_type(column: Column) -> str:
    return column_kind(column)


@dataclass
class Relation:
    """One declared foreign key from the base table to a parent table."""

    key_column: str
    parent_name: str
    parent_label: str
    parent_table: Table
    parent_columns: dict[str, Column]
    parent_pk: str
    parent_scope: object

    def as_dict(self) -> dict:
        return {
            "key_column": self.key_column,
            "table": self.parent_name,
            "label": self.parent_label,
            "columns": [
                {
                    "column": name,
                    "label": column_label(name, prefix=self.parent_label + " ·"),
                    "data_type": value_type(column),
                }
                for name, column in self.parent_columns.items()
            ],
        }


@dataclass
class TableInfo:
    name: str
    label: str
    group: str
    table: Table
    scope: object
    scope_label: str
    columns: dict[str, Column]
    primary_key: list[str]
    relations: dict[str, Relation] = field(default_factory=dict)
    # Virtual sources (Backdated Records datasets) store typed SQL expressions
    # here instead of physical columns; everything else reads through table.c.
    expressions: dict[str, Column] = field(default_factory=dict)
    # Designer labels for virtual columns ("Well" for well_name); physical
    # sources humanise the column name instead.
    column_labels: dict[str, str] = field(default_factory=dict)

    def column_expr(self, name: str):
        """The expression for one catalogue column — the engine's only column seam.

        Physical tables resolve to ``table.c[name]`` exactly as before; a
        dataset source resolves to the shared ``column_expression`` cast that
        reads the value out of the row's JSON ``data``.
        """
        expression = self.expressions.get(name)
        if expression is not None:
            return expression
        return self.table.c[name]

    @property
    def date_columns(self) -> list[str]:
        return [name for name, column in self.columns.items() if value_type(column) == "date"]

    def summary(self) -> dict:
        return {
            "table": self.name,
            "label": self.label,
            "group": self.group,
            "scope": self.scope_label,
            "primary_key": self.primary_key,
            "column_count": len(self.columns),
            "date_columns": self.date_columns,
            "relation_count": len(self.relations),
            "has_created_at": "created_at" in self.columns,
            "has_updated_at": "updated_at" in self.columns,
        }

    def detail(self) -> dict:
        return {
            **self.summary(),
            "columns": [
                {
                    "column": name,
                    "label": self.column_labels.get(name) or column_label(name),
                    "data_type": value_type(column),
                }
                for name, column in self.columns.items()
            ],
            "relations": [relation.as_dict() for relation in sorted(self.relations.values(), key=lambda item: item.key_column)],
        }


def _parent_key(table: Table) -> str | None:
    keys = [column.name for column in table.primary_key.columns]
    if len(keys) != 1:
        return None
    return keys[0]


def _relations_for(info: TableInfo, browsable: dict) -> dict[str, Relation]:
    """One hop out of the base table, using only declared single-column foreign keys."""
    relations: dict[str, Relation] = {}
    for constraint in info.table.foreign_key_constraints:
        if len(constraint.columns) != 1 or len(relations) >= MAX_RELATIONS:
            continue
        parent_column = list(constraint.columns)[0]
        reference = list(constraint.elements)[0].column
        parent_name = reference.table.name
        if parent_name == info.name or parent_name not in browsable:
            continue
        parent = browsable[parent_name]
        parent_pk = _parent_key(parent.table)
        if parent_pk is None or parent_column.name in relations:
            continue
        columns = {column.name: column for column in parent.visible_columns[:MAX_RELATED_COLUMNS]}
        relations[parent_column.name] = Relation(
            key_column=parent_column.name,
            parent_name=parent_name,
            parent_label=table_label(parent_name),
            parent_table=parent.table,
            parent_columns=columns,
            parent_pk=parent_pk,
            parent_scope=parent.scope,
        )
    return relations


def _dataset_sources(engine: Engine, organization_id: str, user_id: str | None = None) -> list[dict]:
    """The workspace's live datasets, in designer order: id, slug, name, columns.

    Restricted datasets are filtered by the caller's grants (Package D §5.3):
    a dataset the caller cannot read never enters the catalog. ``user_id``
    is always supplied by the API paths; internal callers passing None keep
    the capability-gated behaviour.
    """
    from app.models import CustomDataset, CustomDatasetColumn, CustomDatasetGrant
    from app.models import Role, User

    with engine.connect() as connection:
        datasets = list(connection.execute(
            select(
                CustomDataset.__table__.c.id, CustomDataset.__table__.c.slug,
                CustomDataset.__table__.c.name, CustomDataset.__table__.c.access_mode,
                CustomDataset.__table__.c.created_by_user_id,
            )
            .where(
                CustomDataset.__table__.c.organization_id == organization_id,
                CustomDataset.__table__.c.is_deleted.is_(False),
            )
            .order_by(CustomDataset.__table__.c.name)
        ).mappings())
        if user_id and datasets:
            # Roles of this user and owner flag, via the user_roles link table.
            from app.models import user_roles

            role_rows = connection.execute(
                select(Role.__table__.c.id, Role.__table__.c.is_owner)
                .join(user_roles, user_roles.c.role_id == Role.__table__.c.id)
                .where(user_roles.c.user_id == user_id)
            ).all()
            is_owner = any(bool(row[1]) for row in role_rows)
            if not is_owner:
                role_ids = [row[0] for row in role_rows]
                restricted_ids = {
                    item["id"] for item in datasets if (item["access_mode"] or "workspace") == "restricted"
                }
                visible_restricted = {
                    item["id"] for item in datasets
                    if item["id"] in restricted_ids and item["created_by_user_id"] == user_id
                }
                if restricted_ids:
                    from sqlalchemy import or_ as _or

                    grant_rows = connection.execute(
                        select(CustomDatasetGrant.__table__.c.dataset_id).where(
                            CustomDatasetGrant.__table__.c.dataset_id.in_(list(restricted_ids)),
                            _or(
                                CustomDatasetGrant.__table__.c.user_id == user_id,
                                CustomDatasetGrant.__table__.c.role_id.in_(role_ids) if role_ids else CustomDatasetGrant.__table__.c.role_id.is_(None),
                            ),
                        )
                    ).scalars().all()
                    visible_restricted.update(grant_rows)
                    datasets = [
                        item for item in datasets
                        if (item["access_mode"] or "workspace") != "restricted" or item["id"] in visible_restricted
                    ]
        if not datasets:
            return []
        columns_by_dataset: dict[str, list] = {}
        rows = connection.execute(
            select(CustomDatasetColumn.__table__)
            .where(CustomDatasetColumn.__table__.c.dataset_id.in_([item["id"] for item in datasets]))
            .order_by(CustomDatasetColumn.__table__.c.position)
        ).mappings()
        for row in rows:
            columns_by_dataset.setdefault(row["dataset_id"], []).append(dict(row))
    return [{**dict(item), "columns": columns_by_dataset.get(item["id"], [])} for item in datasets]


def _append_dataset_sources(
    catalog: dict[str, TableInfo],
    browsable: dict,
    engine: Engine,
    organization_id: str,
    user_id: str | None = None,
) -> None:
    """One virtual source per Backdated Records dataset (§7).

    The source reads through the shared ``column_expression`` seam over the
    physical ``custom_dataset_rows`` table, so scope, ordering and the
    well/rig/block relations all stay ordinary SQL — only the column list is
    per-dataset. Gated on ``custom-data:read``, mirroring the Database Browser.
    """
    from app.models import CustomDatasetRow
    from app.services.custom_data import typed_column_expression

    row_table = CustomDatasetRow.__table__
    sqlite = engine.dialect.name == "sqlite"
    for dataset in _dataset_sources(engine, organization_id, user_id):
        if len(catalog) >= MAX_TABLES:
            return
        source_name = f"cd:{dataset['slug']}"
        if source_name in catalog:
            continue
        expressions: dict[str, Column] = {}
        for column in dataset["columns"]:
            # .label(key) gives the expression the .name the engine's
            # normalisation reads, without changing the SQL it compiles to.
            expressions[column["key"]] = typed_column_expression(
                key=column["key"], data_type=column["data_type"], column_id=column["id"],
                row_id_col=row_table.c.id, data_col=row_table.c.data, sqlite=sqlite,
            ).label(column["key"])
        info = TableInfo(
            name=source_name,
            label=dataset["name"],
            group="Backdated Records",
            table=row_table,
            scope=lambda org, ds=dataset["id"]: and_(
                row_table.c.organization_id == org,
                row_table.c.dataset_id == ds,
            ),
            scope_label=f"organization_id + dataset {dataset['slug']}",
            columns=dict(expressions),
            primary_key=["id"],
            expressions=expressions,
            column_labels={column["key"]: column["label"] for column in dataset["columns"]},
        )
        # The system timestamps are real columns of the row table, so reports
        # can date-basis on them like any other source.
        info.columns["created_at"] = row_table.c.created_at
        info.columns["updated_at"] = row_table.c.updated_at
        info.relations = _relations_for(info, browsable)
        catalog[source_name] = info


def build_catalog(
    engine: Engine,
    *,
    capabilities: set[str] | frozenset[str] = frozenset(),
    user_id: str | None = None,
    organization_id: str | None = None,
) -> dict[str, TableInfo]:
    """Only policy-approved tables and caller-scoped rows are reportable."""
    browsable = browsable_tables(engine, capabilities=capabilities, user_id=user_id)
    catalog: dict[str, TableInfo] = {}
    for name, browsable_table in browsable.items():
        if len(catalog) >= MAX_TABLES:
            break
        info = TableInfo(
            name=name,
            label=table_label(name),
            group=module_group(name),
            table=browsable_table.table,
            scope=browsable_table.scope,
            scope_label=browsable_table.scope_label,
            columns={column.name: column for column in browsable_table.visible_columns},
            primary_key=browsable_table.primary_key,
        )
        info.relations = _relations_for(info, browsable)
        catalog[name] = info
    if organization_id and ("custom-data:read" in capabilities or "*" in capabilities):
        _append_dataset_sources(catalog, browsable, engine, organization_id, user_id)
    return catalog


def catalog_payload(
    engine: Engine,
    *,
    capabilities: set[str] | frozenset[str] = frozenset(),
    user_id: str | None = None,
    organization_id: str | None = None,
) -> dict:
    catalog = build_catalog(
        engine, capabilities=capabilities, user_id=user_id, organization_id=organization_id
    )
    groups: dict[str, list[str]] = {}
    for info in catalog.values():
        groups.setdefault(info.group, []).append(info.name)
    return {
        "tables": [info.summary() for info in sorted(catalog.values(), key=lambda item: (item.group, item.label))],
        "groups": [
            {"group": group, "tables": sorted(tables)} for group, tables in sorted(groups.items())
        ],
        "table_count": len(catalog),
        "relation_help": "A related column follows one declared foreign key from the report's table to its parent "
                         "(for example entry_id → Daily Cost Entries). No arbitrary joins are possible.",
    }


class CatalogError(ValueError):
    pass


def resolve_column(
    catalog: dict[str, TableInfo],
    *,
    source_table: str,
    source_kind: str,
    column_name: str,
    related_table: str = "",
    related_key_column: str = "",
) -> tuple[Column, str | None, Relation | None]:
    """Find a catalogued column, returning (column, alias suffix, relation)."""
    base = catalog.get(source_table)
    if base is None:
        raise CatalogError(f"The data source {source_table!r} is not available in this workspace.")
    kind = (source_kind or "DATA").upper()
    if kind == "DATA":
        column = base.columns.get(column_name or "")
        if column is None:
            raise CatalogError(f"{base.label} has no column named {column_name!r}.")
        return column, None, None
    if kind != "RELATED":
        raise CatalogError(f"{source_kind!r} is not a supported column source.")
    relation = base.relations.get(related_key_column or "")
    if relation is None:
        raise CatalogError(
            f"{base.label} has no declared link through {related_key_column!r}. Choose one of its foreign keys."
        )
    if related_table and relation.parent_name != related_table:
        raise CatalogError(
            f"{base.label}.{relation.key_column} points at {relation.parent_label}, not {related_table!r}."
        )
    column = relation.parent_columns.get(column_name or "")
    if column is None:
        raise CatalogError(f"{relation.parent_label} has no column named {column_name!r}.")
    return column, relation.key_column, relation


def column_data_type(column: Column) -> str:
    return value_type(column)


def relation_join_condition(relation: Relation, alias):
    """The SQL join predicate for one relation alias (base column handled by the caller)."""
    return alias.c[relation.parent_pk]


def parent_alias_key(relation: Relation) -> str:
    return f"{relation.parent_name}::{relation.key_column}"


def relation_scope_condition(relation: Relation, alias, organization_id: str):
    """Related rows of a tenant-bearing parent stay inside the caller's workspace.

    The predicate uses the join *alias*, never the reflected parent table, so the
    generated statement cannot grow a second, unaliased FROM entry.
    """
    if "organization_id" in alias.c:
        return alias.c.organization_id == organization_id
    return None


def count_table_rows(db: Session, info: TableInfo, organization_id: str) -> int:
    from sqlalchemy import func

    statement = select(func.count()).select_from(info.table).where(info.scope(organization_id))
    return int(db.scalar(statement) or 0)


def no_rows_condition():
    """A deliberately impossible predicate, used when a caller has no scope at all."""
    return false()
