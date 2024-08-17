"""Whole-life cost profiles and the renew-or-stand-still judgement.

A profile states what keeping an asset costs each year --
maintenance, inspection and expected failure cost -- beside its
residual value and disposal cost. The whole-life judgement sets
renewing now (estimate today, annual lines discounted over the
expected life, residual and disposal at the end) against standing
still, where the failure line grows with condition because an
asset kept past its condition does not fail at the profile's
polite rate. Delivery registers live in
:mod:`railora.capital_delivery`.
"""

from __future__ import annotations

from dataclasses import dataclass

from railora import assets, capital, records, values
from railora.errors import ValidationError
from railora.records import money_fields, store_filter
from railora.store import Store, utc_now_iso


@dataclass(frozen=True)
class LifecycleProfile(records.Record):
    asset_code: str
    maintenance_cents_per_year: int
    inspection_cents_per_year: int
    failure_cents_per_year: int
    residual_value_cents: int
    disposal_cost_cents: int
    updated_by: str

    presentation_money = (
        ("maintenance_per_year", "maintenance_cents_per_year"),
        ("inspection_per_year", "inspection_cents_per_year"),
        ("failure_per_year", "failure_cents_per_year"),
        ("residual_value", "residual_value_cents"),
        ("disposal_cost", "disposal_cost_cents"),
    )

    @property
    def annual_cost_cents(self) -> int:
        """What keeping the asset costs in a year, all three lines."""
        return (
            self.maintenance_cents_per_year
            + self.inspection_cents_per_year
            + self.failure_cents_per_year
        )

    def presentation_extra(self) -> values.Report:
        return {
            **super().presentation_extra(),
            **money_fields(annual_cost=self.annual_cost_cents),
        }


_PROFILE_SELECT = (
    "SELECT asset_code, maintenance_cents_per_year, inspection_cents_per_year, "
    "failure_cents_per_year, residual_value_cents, disposal_cost_cents, updated_by "
    "FROM lifecycle_profiles "
)
_profile_from_row = records.row_factory(LifecycleProfile)

get_profile = records.key_getter(
    _PROFILE_SELECT + "WHERE asset_code = ?",
    _profile_from_row,
    "lifecycle profile",
    prepare=lambda code: values.require_code(str(code), field="asset code"),
)

list_profiles = records.list_factory(
    _PROFILE_SELECT,
    _profile_from_row,
    "asset_code",
    (store_filter("asset_code", "asset_code", assets.asset_code_or_none),),
)


def profile_or_none(store: Store, asset_code: str) -> LifecycleProfile | None:
    return store.optional(
        _PROFILE_SELECT + "WHERE asset_code = ?", (asset_code,), _profile_from_row
    )


@dataclass(frozen=True)
class ProfileDraft:
    """A whole-life cost profile as the asset owner states it."""

    maintenance_cents_per_year: int = 0
    inspection_cents_per_year: int = 0
    failure_cents_per_year: int = 0
    residual_value_cents: int = 0
    disposal_cost_cents: int = 0


def set_profile(
    store: Store, actor: str | None, asset_code: str, draft: ProfileDraft
) -> LifecycleProfile:
    """State or restate an asset's whole-life cost profile whole."""
    fields = {
        name: values.int_range(getattr(draft, name), name, 0, 10**11)
        for name in (
            "maintenance_cents_per_year",
            "inspection_cents_per_year",
            "failure_cents_per_year",
            "residual_value_cents",
            "disposal_cost_cents",
        )
    }
    with store.mutation(actor) as who:
        asset = assets.live_asset(store, asset_code, "profiled for whole-life cost")
        if profile_or_none(store, asset.code) is None:
            store.execute(
                "INSERT INTO lifecycle_profiles(asset_code, "
                "maintenance_cents_per_year, inspection_cents_per_year, "
                "failure_cents_per_year, residual_value_cents, disposal_cost_cents, "
                "updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (asset.code, *fields.values(), who, utc_now_iso()),
            )
        else:
            store.execute(
                "UPDATE lifecycle_profiles SET maintenance_cents_per_year = ?, "
                "inspection_cents_per_year = ?, failure_cents_per_year = ?, "
                "residual_value_cents = ?, disposal_cost_cents = ?, "
                "updated_by = ?, updated_at = ? WHERE asset_code = ?",
                (*fields.values(), who, utc_now_iso(), asset.code),
            )
        store.audit(
            who,
            "capital.lifecycle_profile",
            "asset",
            asset.code,
            f"annual {values.format_money(sum(list(fields.values())[:3]))}",
        )
    return get_profile(store, asset_code)


def whole_life_cost(
    store: Store,
    asset_code: str,
    *,
    years: int | None = None,
    discount_rate_bp: int = capital.DEFAULT_DISCOUNT_RATE_BP,
) -> values.Report:
    """Renew now against stand still, over the asset's expected life.

    Renewing costs the register's renewal estimate today plus the
    profile's annual cost discounted over the life, less residual
    value at the end, plus disposal. Standing still costs the same
    annual lines with the failure line grown by condition -- poor
    doubles it, critical trebles it -- because an asset kept past
    its condition does not fail at the profile's polite rate. The
    cheaper course is named; the figures stand beside it.
    """
    asset = assets.get_asset(store, asset_code)
    profile = profile_or_none(store, asset.code)
    horizon = values.int_range(
        asset.expected_life_years if years is None else years, "years", 1, 150
    )
    rate = values.int_range(discount_rate_bp, "discount_rate_bp", 0, 2000)
    annual = profile.annual_cost_cents if profile else 0
    failure = profile.failure_cents_per_year if profile else 0
    residual = profile.residual_value_cents if profile else 0
    disposal = profile.disposal_cost_cents if profile else 0
    failure_multiplier = {"good": 1, "fair": 1, "poor": 2, "critical": 3}[
        asset.condition_grade
    ]
    renew_total = (
        asset.renewal_cost_cents
        + capital.annuity_present_value_cents(annual, horizon, rate)
        - capital.present_value_cents(residual, horizon, rate)
        + capital.present_value_cents(disposal, horizon, rate)
    )
    stand_still_annual = annual + failure * (failure_multiplier - 1)
    stand_still_total = capital.annuity_present_value_cents(
        stand_still_annual, horizon, rate
    )
    return {
        "asset_code": asset.code,
        "asset_kind": asset.kind,
        "condition_grade": asset.condition_grade,
        "years": horizon,
        "discount_rate_bp": rate,
        "profile_stated": profile is not None,
        "failure_multiplier": failure_multiplier,
        "stand_still_annual_cents": stand_still_annual,
        **money_fields(
            annual_cost=annual,
            renewal_cost=asset.renewal_cost_cents,
            renew_total=renew_total,
            stand_still_total=stand_still_total,
            saving=stand_still_total - renew_total,
        ),
        "cheaper": "renew" if renew_total < stand_still_total else "stand_still",
        "partial": profile is None,
    }


def sensitivity(
    store: Store,
    asset_code: str,
    *,
    rates_bp: tuple[int, ...] = (0, 175, capital.DEFAULT_DISCOUNT_RATE_BP, 700),
) -> values.Report:
    """The renew-or-stand-still verdict across discount rates.

    A judgement that only holds at one discount rate is a
    judgement about the rate, not the asset. Sensitivity reruns
    the whole-life comparison at each stated rate -- undiscounted,
    half the default, the default, double it unless the caller
    states others -- and names whether the verdict flips anywhere
    in the range, so a marginal renewal is argued as marginal.
    """
    if not rates_bp or len(rates_bp) > 12:
        raise ValidationError(
            "sensitivity states between one and twelve discount rates",
            code="sensitivity_rates",
        )
    judged = [
        whole_life_cost(store, asset_code, discount_rate_bp=rate) for rate in rates_bp
    ]
    verdicts = {str(row["cheaper"]) for row in judged}
    asset = assets.get_asset(store, asset_code)
    return {
        "asset_code": asset.code,
        "condition_grade": asset.condition_grade,
        "rates_bp": list(rates_bp),
        "rows": [
            {
                "discount_rate_bp": row["discount_rate_bp"],
                "cheaper": row["cheaper"],
                "renew_total_cents": row["renew_total_cents"],
                "stand_still_total_cents": row["stand_still_total_cents"],
                "saving_cents": row["saving_cents"],
            }
            for row in judged
        ],
        "verdict_stable": len(verdicts) == 1,
        "verdicts_seen": sorted(verdicts),
        "partial": any(bool(row["partial"]) for row in judged),
    }
