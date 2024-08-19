"""Schema migration 62: asset renewal and capital planning.

Append-only; see migrations.py. The asset register knew each asset's
condition, expected life and renewal estimate, and the renewal plan
ranked what an engineer would worry about first -- but nothing held
the decision that follows: which renewals form a programme, what
each programme year may spend, where the money comes from, how a
candidate scored against its rivals, which possession gives it the
line, or what risk was accepted when it slipped a year. A renewal
was a report row, never a funded commitment.

What needs storing is the programme itself (a named span of years
with the discount rate its appraisals use), one budget row per
programme year, the funding tranches pledged against those years,
the renewal candidates raised against assets with their estimated
cost, annual benefit and scored points, the append-only assessments
that froze a candidate's score on a day, allocations tying a
candidate to a tranche's money, the possession links that give an
approved renewal its access, deferrals recording the risk accepted
when a target year moves, whole-life cost profiles per asset, and
the spend entries charged against a candidate as work proceeds.

Money is integer USD cents, rates integer basis points, scores
integer points and benefit-cost ratios integer tenths, the same
exact-integer rule the rest of the product applies. Age, remaining
life, budget headroom, deferred risk and whole-life totals are
judged live from the registers, never stored, so a report can never
disagree with the rows it summarises.
"""

from __future__ import annotations

from railora import migrations_sql as ms

_PROGRAMME_FK = "programme_code TEXT NOT NULL REFERENCES capital_programmes(code),"
_PROGRAMME_FK_NULL = "programme_code TEXT REFERENCES capital_programmes(code),"
_ASSET_FK = "asset_code TEXT NOT NULL REFERENCES infrastructure_assets(code),"
_CANDIDATE_FK = "candidate_id INTEGER NOT NULL REFERENCES renewal_candidates(id),"
_YEAR = "year INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),"
_TARGET_YEAR = "target_year INTEGER NOT NULL CHECK (target_year BETWEEN 2000 AND 2100),"
_POINTS = "INTEGER NOT NULL DEFAULT 0 CHECK ({name} BETWEEN 0 AND 100),"
_PROGRAMME_STATUS = ms.checked("status", "'draft', 'active', 'closed'", "draft")
_YEAR_STATUS = ms.checked("status", "'planned', 'frozen', 'closed'", "planned")
_TRANCHE_SOURCE = ms.checked("source", "'grant', 'loan', 'operating', 'reserve'")
_TRANCHE_STATUS = ms.checked(
    "status", "'pledged', 'confirmed', 'drawn', 'expired', 'cancelled'", "pledged"
)
_CANDIDATE_REASON = ms.checked(
    "reason",
    "'life_expired', 'condition', 'defect', 'inspection', 'obsolescence', 'safety'",
)
_CANDIDATE_STATUS = ms.checked(
    "status",
    "'proposed', 'approved', 'deferred', 'rejected', 'completed', 'cancelled'",
    "proposed",
)
_VERDICT = ms.checked("verdict", "'fund', 'consider', 'defer'")
_ALLOCATION_STATUS = ms.checked("status", "'allocated', 'released', 'spent'", "allocated")
_LINK_STATUS = ms.checked("status", "'planned', 'confirmed', 'completed', 'cancelled'", "planned")
_SPEND_KIND = ms.checked("kind", "'design', 'materials', 'labour', 'possession', 'other'")
_SPEND_STATUS = ms.checked("status", "'recorded', 'approved', 'reversed'", "recorded")
_MONEY = "INTEGER NOT NULL DEFAULT 0 CHECK ({name} BETWEEN 0 AND 100000000000),"


def _points(name: str) -> str:
    return f"{name} " + _POINTS.format(name=name)


def _money(name: str) -> str:
    return f"{name} " + _MONEY.format(name=name)


CAPITAL_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        62,
        (
            # One capital programme: a named span of years appraised
            # at one discount rate. Approval and closure are dated
            # acts by a second person, judged in the domain where
            # the actors are known; the schema only keeps the span
            # sane and a closed programme dated.
            f"""
            CREATE TABLE capital_programmes (
                {ms.CODE_PK}
                name TEXT NOT NULL,
                starts_year INTEGER NOT NULL
                    CHECK (starts_year BETWEEN 2000 AND 2100),
                ends_year INTEGER NOT NULL
                    CHECK (ends_year BETWEEN 2000 AND 2100),
                discount_rate_bp INTEGER NOT NULL DEFAULT 350
                    CHECK (discount_rate_bp BETWEEN 0 AND 2000),
                {_PROGRAMME_STATUS}
                approved_by TEXT, closed_on TEXT,
                {ms.CREATED_BY_AT}
                CHECK (ends_year >= starts_year),
                CHECK (ends_year - starts_year <= 30),
                CHECK ((status = 'closed') = (closed_on IS NOT NULL)),
                CHECK (status = 'draft' OR approved_by IS NOT NULL)
            )
            """,
            # One budget per programme year. Contingency is stated
            # in basis points of the budget and held back from
            # allocation unless a year is frozen with it released,
            # which the domain judges; the row only stores the
            # figures the year was set with.
            f"""
            CREATE TABLE programme_years (
                {ms.ID_PK}
                {_PROGRAMME_FK}
                {_YEAR}
                budget_cents INTEGER NOT NULL
                    CHECK (budget_cents BETWEEN 0 AND 100000000000),
                contingency_bp INTEGER NOT NULL DEFAULT 1000
                    CHECK (contingency_bp BETWEEN 0 AND 5000),
                {_YEAR_STATUS}
                {ms.CREATED_BY_AT}
                UNIQUE (programme_code, year)
            )
            """,
            # Funding tranches: money pledged against one programme
            # year from one source. A tranche funds allocations
            # only once confirmed by a second person, and expires
            # unspent after its stated date; both are domain acts,
            # the row keeps the promise and its state.
            f"""
            CREATE TABLE funding_tranches (
                {ms.REFERENCE_ID}
                {_PROGRAMME_FK}
                {_YEAR}
                {_TRANCHE_SOURCE}
                amount_cents INTEGER NOT NULL
                    CHECK (amount_cents BETWEEN 1 AND 100000000000),
                {_TRANCHE_STATUS}
                expires_on TEXT, confirmed_by TEXT,
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (status NOT IN ('confirmed', 'drawn')
                    OR confirmed_by IS NOT NULL)
            )
            """,
            # Renewal candidates: one proposed renewal of one asset,
            # optionally inside a programme. Cost and annual benefit
            # are the appraisal inputs; safety, reliability and
            # capacity points are the scored judgement beside them.
            # Completion is dated and renews the asset itself.
            f"""
            CREATE TABLE renewal_candidates (
                {ms.REFERENCE_ID}
                {_ASSET_FK}
                {_PROGRAMME_FK_NULL}
                {ms.TITLE}
                {_CANDIDATE_REASON}
                estimated_cost_cents INTEGER NOT NULL
                    CHECK (estimated_cost_cents BETWEEN 1 AND 100000000000),
                {_money("annual_benefit_cents")}
                {_points("safety_points")}
                {_points("reliability_points")}
                {_points("capacity_points")}
                {_TARGET_YEAR}
                {_CANDIDATE_STATUS}
                completed_on TEXT,
                {ms.CREATED_BY_AT}
                CHECK ((status = 'completed') = (completed_on IS NOT NULL))
            )
            """,
            # Assessments freeze a candidate's score on a day:
            # condition, age and defect evidence read from the asset
            # registers, the benefit-cost ratio in tenths, and the
            # verdict the total earns. Append-only, so a later
            # rescore never rewrites what a funding round saw.
            f"""
            CREATE TABLE candidate_assessments (
                {ms.REFERENCE_ID}
                {_CANDIDATE_FK}
                assessed_on TEXT NOT NULL,
                {_points("condition_points")}
                {_points("age_points")}
                {_points("defect_points")}
                benefit_cost_tenths INTEGER NOT NULL
                    CHECK (benefit_cost_tenths BETWEEN 0 AND 100000),
                total_points INTEGER NOT NULL
                    CHECK (total_points BETWEEN 0 AND 1000),
                {_VERDICT}
                {ms.NOTE}
                assessed_by TEXT NOT NULL, created_at TEXT NOT NULL
            )
            """,
            # Allocations tie a candidate to one tranche's money in
            # that tranche's programme year. The programme and year
            # are restated from the tranche so a year's committed
            # total is one indexed sum; the domain refuses any
            # allocation the tranche, the year budget or the
            # candidate estimate cannot carry.
            f"""
            CREATE TABLE capital_allocations (
                {ms.REFERENCE_ID}
                {_CANDIDATE_FK}
                tranche_id INTEGER NOT NULL REFERENCES funding_tranches(id),
                {_PROGRAMME_FK}
                {_YEAR}
                amount_cents INTEGER NOT NULL
                    CHECK (amount_cents BETWEEN 1 AND 100000000000),
                {_ALLOCATION_STATUS}
                {ms.CREATED_END}
            )
            """,
            # Possession links give an approved renewal its access
            # to the line. One link per candidate and possession;
            # the domain judges that the possession sits on the
            # asset's own section where the asset has one.
            f"""
            CREATE TABLE renewal_possession_links (
                {ms.REFERENCE_ID}
                {_CANDIDATE_FK}
                possession_id INTEGER NOT NULL REFERENCES possessions(id),
                {_LINK_STATUS}
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                UNIQUE (candidate_id, possession_id)
            )
            """,
            # Deferrals record a target year moving later, with the
            # risk points accepted by doing so and the second
            # person who approved accepting them. The candidate's
            # target year moves with the row; history stays here.
            f"""
            CREATE TABLE renewal_deferrals (
                {ms.REFERENCE_ID}
                {_CANDIDATE_FK}
                deferred_on TEXT NOT NULL,
                from_year INTEGER NOT NULL
                    CHECK (from_year BETWEEN 2000 AND 2100),
                to_year INTEGER NOT NULL
                    CHECK (to_year BETWEEN 2000 AND 2100),
                {ms.REASON}
                {_points("risk_points")}
                approved_by TEXT NOT NULL,
                {ms.CREATED_BY_AT}
                CHECK (to_year > from_year)
            )
            """,
            # Whole-life cost profile per asset: the yearly cost of
            # keeping it -- maintenance, inspection, expected
            # failure cost -- beside residual and disposal figures,
            # so renewal is judged against the cost of standing
            # still. One profile per asset, restated whole.
            f"""
            CREATE TABLE lifecycle_profiles (
                asset_code TEXT PRIMARY KEY
                    REFERENCES infrastructure_assets(code),
                {_money("maintenance_cents_per_year")}
                {_money("inspection_cents_per_year")}
                {_money("failure_cents_per_year")}
                {_money("residual_value_cents")}
                {_money("disposal_cost_cents")}
                updated_by TEXT NOT NULL, updated_at TEXT NOT NULL
            )
            """,
            # Spend charged against a candidate as work proceeds.
            # Approval is a second person; reversal keeps the row
            # and removes it from every total, so the audit trail
            # and the money never part company.
            f"""
            CREATE TABLE capital_spend (
                {ms.REFERENCE_ID}
                {_CANDIDATE_FK}
                spent_on TEXT NOT NULL,
                {_SPEND_KIND}
                amount_cents INTEGER NOT NULL
                    CHECK (amount_cents BETWEEN 1 AND 100000000000),
                invoice_ref TEXT NOT NULL DEFAULT '',
                {_SPEND_STATUS}
                approved_by TEXT,
                {ms.CREATED_BY_AT}
                CHECK (status <> 'approved' OR approved_by IS NOT NULL)
            )
            """,
            "CREATE INDEX programme_years_programme_idx ON programme_years(programme_code, year)",
            (
                "CREATE INDEX funding_tranches_year_idx "
                "ON funding_tranches(programme_code, year, status)"
            ),
            "CREATE INDEX renewal_candidates_asset_idx ON renewal_candidates(asset_code, status)",
            (
                "CREATE INDEX renewal_candidates_programme_idx "
                "ON renewal_candidates(programme_code, target_year, status)"
            ),
            (
                "CREATE INDEX candidate_assessments_candidate_idx "
                "ON candidate_assessments(candidate_id, assessed_on DESC, id DESC)"
            ),
            (
                "CREATE INDEX capital_allocations_candidate_idx "
                "ON capital_allocations(candidate_id, status)"
            ),
            (
                "CREATE INDEX capital_allocations_tranche_idx "
                "ON capital_allocations(tranche_id, status)"
            ),
            (
                "CREATE INDEX capital_allocations_year_idx "
                "ON capital_allocations(programme_code, year, status)"
            ),
            (
                "CREATE INDEX renewal_links_candidate_idx "
                "ON renewal_possession_links(candidate_id, status)"
            ),
            (
                "CREATE INDEX renewal_links_possession_idx "
                "ON renewal_possession_links(possession_id, status)"
            ),
            (
                "CREATE INDEX renewal_deferrals_candidate_idx "
                "ON renewal_deferrals(candidate_id, deferred_on)"
            ),
            (
                "CREATE INDEX capital_spend_candidate_idx "
                "ON capital_spend(candidate_id, status, spent_on)"
            ),
        ),
    ),
)
