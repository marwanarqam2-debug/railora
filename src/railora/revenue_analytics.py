"""Revenue analytics: digest, trend, export and snapshot.

The digest gathers the period into one attention list -- catalogue
entries expiring, quotas exhausted, corporate charges ageing past
terms, shares incomplete, forecasts missing confidence, evasion
leaking past recovery -- beside the boards that state each in
full. The trend chunks the window into months of retained revenue,
charges and surveys. Registers export as CSV or a
contract-validated JSON snapshot; the contract itself lives in
:mod:`railora.revenue_contract`.
"""

from __future__ import annotations

from datetime import date, timedelta

from railora import records, register_export, revenue, revenue_contract, values
from railora import revenue_allocation as allocation
from railora import revenue_corporate as corporate
from railora import revenue_pricing as pricing
from railora import revenue_quotas as quotas
from railora import revenue_reports as reports
from railora.store import Store


@values.dated_report
def digest(store: Store, from_date: str, to_date: str, *, day: date) -> values.Report:
    """The period's whole revenue story with an attention list."""
    catalogue = reports.catalogue_board(store, on_date=day.isoformat())
    quota = reports.quota_board(store, on_date=day.isoformat())
    corp = reports.corporate_board(store, on_date=day.isoformat())
    alloc = reports.allocation_board(store, on_date=day.isoformat())
    forecast = reports.forecast_board(store, on_date=day.isoformat())
    evasion = reports.evasion_board(store, from_date, to_date)
    mix = reports.revenue_mix(store, from_date, to_date)
    attention: list[values.Report] = []
    for code in values.text_rows(catalogue["expiring_30d"]):
        attention.append({"kind": "catalogue_expiring", "catalogue": code})
    for reference in values.text_rows(quota["exhausted"]):
        attention.append({"kind": "quota_exhausted", "quota": reference})
    for code in values.text_rows(corp["over_limit"]):
        attention.append({"kind": "corporate_over_limit", "account": code})
    if not alloc["shares_complete"]:
        attention.append(
            {"kind": "allocation_shares_incomplete", "share_bp": alloc["covering_share_bp"]}
        )
    for reference in values.text_rows(forecast["confidence_missed"]):
        attention.append({"kind": "forecast_confidence_missed", "forecast": reference})
    if evasion["partial"]:
        attention.append(
            {
                "kind": "evasion_leakage_above_recovery",
                "estimated_leakage_cents": evasion["estimated_leakage_cents"],
            }
        )
    return {
        **values.range_fields(from_date, to_date),
        "live_catalogue_entries": len(values.report_rows(catalogue["live_entries"])),
        "open_quotas": quota["open_quotas"],
        "corporate_exposure_cents": corp["exposure_cents"],
        "covering_share_bp": alloc["covering_share_bp"],
        "published_forecasts": forecast["published_forecasts"],
        "total_revenue_cents": mix["total_cents"],
        "attention": attention,
        "attention_count": len(attention),
        "partial": bool(attention),
    }


@values.range_report
def trend(store: Store, first: date, last: date) -> values.Report:
    """Monthly chunks: retained revenue, tickets, charges, surveys."""
    months: list[values.Report] = []
    cursor = first.replace(day=1)
    while cursor <= last:
        month_end = (
            cursor.replace(year=cursor.year + 1, month=1) - timedelta(days=1)
            if cursor.month == 12
            else cursor.replace(month=cursor.month + 1) - timedelta(days=1)
        )
        low, high = cursor.isoformat(), month_end.isoformat()
        retained = allocation.retained_revenue_cents(store, low, high)
        charges = [
            charge
            for charge in corporate.list_charges(store)
            if low <= charge.charged_on <= high and charge.status != "void"
        ]
        surveys = [
            survey
            for survey in allocation.list_surveys(store, status="accepted")
            if low <= survey.surveyed_on <= high
        ]
        months.append(
            {
                "month": low[:7],
                "retained_cents": retained,
                "tickets": allocation.ticket_count(store, low, high),
                "corporate_charges": len(charges),
                "corporate_charged_cents": sum(c.amount_cents for c in charges),
                "surveys": len(surveys),
                "survey_invalid_rate_bp": (
                    sum(s.invalid_count for s in surveys)
                    * 10000
                    // max(sum(s.checked_count for s in surveys), 1)
                    if surveys
                    else None
                ),
            }
        )
        cursor = month_end + timedelta(days=1)
    return {
        "months": months,
        "total_retained_cents": sum(int(str(m["retained_cents"])) for m in months),
        "partial": any(int(str(m["retained_cents"])) == 0 for m in months),
    }


def _rows(loader: object, store: Store) -> list[values.Report]:
    return [row.to_dict() for row in loader(store)]  # type: ignore[operator]


def _allocation_lines(store: Store) -> list[values.Report]:
    lines = records.dict_rows(
        store,
        "SELECT r.reference AS run_reference, l.operator_code, l.share_bp, "
        "l.amount_cents FROM allocation_lines l "
        "JOIN allocation_runs r ON r.id = l.run_id "
        "ORDER BY r.reference, l.share_bp DESC",
        (),
    )
    for line in lines:
        line.update(records.money_presentation(amount=int(str(line["amount_cents"]))))
    return lines


REGISTERS: register_export.RegisterTable = {
    "refund_policies": (
        ("code", "name", "status", "tier_count", "catalogue_entries"),
        lambda store: _rows(revenue.list_policies, store),
    ),
    "refund_policy_tiers": (
        ("policy_code", "min_hours", "refund_bp", "exchange_fee_cents"),
        lambda store: _rows(revenue.list_tiers, store),
    ),
    "fare_catalogue": (
        (
            "code",
            "fare",
            "title",
            "channel",
            "class",
            "valid_from",
            "valid_to",
            "discount_bp",
            "status",
        ),
        lambda store: _rows(revenue.list_entries, store),
    ),
    "pricing_rules": (
        (
            "reference",
            "catalogue_code",
            "name",
            "kind",
            "threshold_bp",
            "adjustment_bp",
            "priority",
            "status",
        ),
        lambda store: _rows(pricing.list_rules, store),
    ),
    "advance_quotas": (
        (
            "reference",
            "catalogue_code",
            "service",
            "date",
            "class",
            "quota_seats",
            "sold",
            "remaining",
            "status",
        ),
        lambda store: _rows(quotas.list_quotas, store),
    ),
    "corporate_accounts": (
        (
            "code",
            "name",
            "discount_bp",
            "credit_limit_cents",
            "exposure_cents",
            "headroom_cents",
            "status",
        ),
        lambda store: _rows(corporate.list_accounts, store),
    ),
    "corporate_charges": (
        (
            "reference",
            "account_code",
            "ticket_reference",
            "amount_cents",
            "charged_on",
            "status",
            "invoice_reference",
        ),
        lambda store: _rows(corporate.list_charges, store),
    ),
    "revenue_operators": (
        ("code", "name", "status", "active_agreements", "allocated_cents"),
        lambda store: _rows(allocation.list_operators, store),
    ),
    "allocation_agreements": (
        (
            "reference",
            "operator_code",
            "origin",
            "destination",
            "share_bp",
            "valid_from",
            "valid_to",
            "status",
        ),
        lambda store: _rows(allocation.list_agreements, store),
    ),
    "allocation_runs": (
        (
            "reference",
            "period_from",
            "period_to",
            "total_cents",
            "status",
            "line_count",
            "balanced",
        ),
        lambda store: _rows(allocation.list_runs, store),
    ),
    "allocation_lines": (
        ("run_reference", "operator_code", "share_bp", "amount_cents"),
        _allocation_lines,
    ),
    "revenue_forecasts": (
        (
            "reference",
            "period_from",
            "period_to",
            "basis",
            "expected_tickets",
            "expected_cents",
            "confidence_bp",
            "status",
        ),
        lambda store: _rows(allocation.list_forecasts, store),
    ),
    "evasion_surveys": (
        (
            "reference",
            "surveyed_on",
            "station_code",
            "checked_count",
            "invalid_count",
            "invalid_rate_bp",
            "estimated_loss_cents",
            "status",
        ),
        lambda store: _rows(allocation.list_surveys, store),
    ),
}


def export_csv(store: Store, kind: str) -> str:
    """One revenue register as CSV text."""
    return register_export.export_csv(store, REGISTERS, kind)


def snapshot(store: Store) -> values.Report:
    """Every revenue register as one contract-validated snapshot."""
    gathered = register_export.snapshot(store, "railora-revenue", REGISTERS)
    verdict = revenue_contract.validate_snapshot(gathered)
    gathered["contract_valid"] = verdict["valid"]
    gathered["contract_violations"] = verdict["violations"]
    gathered["partial"] = not verdict["valid"]
    return gathered


def contract_check(store: Store) -> values.Report:
    """The live snapshot judged against its data contract."""
    gathered = register_export.snapshot(store, "railora-revenue", REGISTERS)
    return revenue_contract.validate_snapshot(gathered)
