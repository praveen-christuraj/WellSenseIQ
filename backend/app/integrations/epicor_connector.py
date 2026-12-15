"""Read-only integration boundary for a future authorized Epicor ERP connector.

Per WellSenseIQ architecture rules:
* No unverified Epicor REST/OData endpoints are called here.
* No ERP credentials are stored in source code or environment defaults.
* No transactions are ever posted back to Epicor (strictly read-only).
* Before enabling a live implementation, confirm Epicor product version,
  deployment model, authentication mechanism, licensing, available read-only
  services and IT/security approval.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class EpicorInvoiceSnapshot:
    """Normalized read-only projection of a single Epicor AP invoice record."""

    epicor_company: str
    supplier_code: str
    ap_invoice_ref: str
    vendor_invoice_number: str
    currency_code: str
    invoice_amount: Decimal
    external_status: str
    registered_date: date | None = None
    approved_date: date | None = None
    payment_scheduled_date: date | None = None
    payment_reference: str = ""
    paid_amount: Decimal | None = None
    payment_date: date | None = None


@runtime_checkable
class EpicorReadOnlyConnector(Protocol):
    """Contract for an authorized read-only Epicor connector implementation."""

    connector_name: str
    is_configured: bool

    def fetch_invoices_since(
        self,
        *,
        organization_id: str,
        epicor_company: str,
        since_date: date | None = None,
    ) -> list[EpicorInvoiceSnapshot]:
        """Fetch read-only AP invoice snapshots updated on or after ``since_date``."""
        ...

    def lookup_invoice(
        self,
        *,
        organization_id: str,
        epicor_company: str,
        ap_invoice_ref: str,
    ) -> EpicorInvoiceSnapshot | None:
        """Fetch a single AP invoice snapshot by Epicor AP reference."""
        ...


class EpicorNotConfiguredConnector:
    """Default safe connector placeholder when no live ERP API is authorized."""

    connector_name = "none (file-based reconciliation active)"
    is_configured = False

    def fetch_invoices_since(
        self,
        *,
        organization_id: str,
        epicor_company: str,
        since_date: date | None = None,
    ) -> list[EpicorInvoiceSnapshot]:
        raise NotImplementedError(
            "Direct Epicor API integration is not configured. Use CSV/XLSX Epicor Reconciliation "
            "or manual Epicor tracking until a read-only connector is approved and provisioned."
        )

    def lookup_invoice(
        self,
        *,
        organization_id: str,
        epicor_company: str,
        ap_invoice_ref: str,
    ) -> EpicorInvoiceSnapshot | None:
        raise NotImplementedError(
            "Direct Epicor API integration is not configured. Use CSV/XLSX Epicor Reconciliation "
            "or manual Epicor tracking until a read-only connector is approved and provisioned."
        )


def get_epicor_connector() -> EpicorReadOnlyConnector:
    """Return the active read-only Epicor connector (file-based placeholder by default)."""
    return EpicorNotConfiguredConnector()
