"""Schema migration 63: revenue management and fare products.

Append-only; see migrations.py. The railway could price a leg from a
fare product, nest fare buckets inside seat inventory, refund by a
fixed ladder, exchange for a flat fee, bill freight customers and
inspect tickets for penalty fares -- but none of that was managed as
revenue. A fare product had no catalogue life (no channel, validity
window or advance-purchase terms), pricing never answered demand,
cheap advance seats had no quota of their own, the refund ladder was
code rather than a policy an operator could state and approve,
corporate travellers had no account to charge, through-ticket money
was never split between operators, nobody forecast a period against
what tickets actually did, and fare evasion was counted check by
check without ever being estimated as lost revenue.

What needs storing is the managed layer above those registers: the
fare catalogue entry that wraps one fare product for one channel and
validity window, the refund policy and its hour tiers the entry
points at, the dynamic pricing rules that adjust its price by demand
and notice, the advance-purchase quota capping cheap seats on one
service, the corporate account and the charges raised against it
(and the freight invoice they eventually ride on), the operators
sharing through revenue under dated allocation agreements, the
allocation runs that froze one period's split line by line, the
revenue forecasts a period is judged against, and the evasion
surveys whose invalid rate prices the leakage.

Money is integer USD cents, discounts, shares and confidence integer
basis points, and every derived figure -- load factor, quota
remaining, credit headroom, forecast variance, evasion loss -- is
judged live from tickets, inventory and inspections, never stored,
so a board can never disagree with the rows it summarises. The one
exception is an allocation run: a split other operators were paid
from is a frozen fact, so its lines are stored exactly as approved.
"""

from __future__ import annotations

from railora import migrations_sql as ms

_CATALOGUE_FK = "catalogue_code TEXT NOT NULL REFERENCES fare_catalogue(code),"
_POLICY_FK = "policy_code TEXT NOT NULL REFERENCES refund_policies(code),"
_ACCOUNT_FK = "account_code TEXT NOT NULL REFERENCES corporate_accounts(code),"
_OPERATOR_FK = "operator_code TEXT NOT NULL REFERENCES revenue_operators(code),"
_VALIDITY = "valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,"
_PERIOD = "period_from TEXT NOT NULL, period_to TEXT NOT NULL,"
_CATALOGUE_CHANNEL = ms.checked(
    "channel", "'station', 'online', 'mobile', 'corporate', 'agent', 'all'", "all"
)
_CATALOGUE_CLASS = ms.checked("travel_class", "'any', 'standard', 'first'", "any")
_LIFECYCLE = ms.checked("status", "'draft', 'active', 'retired'", "draft")
_RULE_KIND = ms.checked(
    "kind",
    "'demand', 'advance', 'peak', 'offpeak', 'weekend', 'group', 'corporate', 'loyalty'",
)
_RULE_STATUS = ms.checked("status", "'draft', 'active', 'retired'", "draft")
_QUOTA_STATUS = ms.checked("status", "'open', 'closed'", "open")
_ACCOUNT_STATUS = ms.checked("status", "'active', 'suspended', 'closed'", "active")
_CHARGE_STATUS = ms.checked("status", "'pending', 'invoiced', 'paid', 'void'", "pending")
_OPERATOR_STATUS = ms.checked("status", "'active', 'inactive'", "active")
_AGREEMENT_STATUS = ms.checked("status", "'draft', 'active', 'expired', 'cancelled'", "draft")
_RUN_STATUS = ms.checked("status", "'draft', 'approved', 'settled', 'void'", "draft")
_FORECAST_BASIS = ms.checked("basis", "'trend', 'seasonal', 'timetable', 'manual'")
_FORECAST_STATUS = ms.checked("status", "'draft', 'published', 'superseded'", "draft")
_SURVEY_STATUS = ms.checked("status", "'recorded', 'accepted', 'void'", "recorded")
_BP = "INTEGER NOT NULL DEFAULT 0 CHECK ({name} BETWEEN 0 AND 10000),"
_MONEY = "INTEGER NOT NULL DEFAULT 0 CHECK ({name} BETWEEN 0 AND 100000000000),"


def _bp(name: str) -> str:
    return f"{name} " + _BP.format(name=name)


def _money(name: str) -> str:
    return f"{name} " + _MONEY.format(name=name)


REVENUE_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        63,
        (
            # A refund/exchange policy: a named ladder an operator
            # states, a second person activates, and catalogue
            # entries point at. The fixed code ladder stays the
            # default for bare fare products; a policy is how a
            # managed product refunds differently on purpose.
            f"""
            CREATE TABLE refund_policies (
                {ms.CODE_PK}
                name TEXT NOT NULL,
                {_LIFECYCLE}
                approved_by TEXT,
                {ms.CREATED_BY_AT}
                CHECK (status = 'draft' OR approved_by IS NOT NULL)
            )
            """,
            # One rung of the ladder: at least this many hours
            # before departure, refund this share and charge this
            # exchange fee. Hours are unique per policy so the
            # applicable rung is never ambiguous.
            f"""
            CREATE TABLE refund_policy_tiers (
                {ms.ID_PK}
                {_POLICY_FK}
                min_hours INTEGER NOT NULL CHECK (min_hours BETWEEN 0 AND 8760),
                {_bp("refund_bp")}
                exchange_fee_cents INTEGER NOT NULL DEFAULT 0
                    CHECK (exchange_fee_cents BETWEEN 0 AND 1000000),
                {ms.CREATED_BY_AT}
                UNIQUE (policy_code, min_hours)
            )
            """,
            (
                "CREATE INDEX refund_tiers_policy_idx "
                "ON refund_policy_tiers(policy_code, min_hours DESC)"
            ),
            # The catalogue entry: one fare product offered through
            # one channel, in one class scope, inside one validity
            # window, bought between advance_min and advance_max
            # days ahead, at a stated discount off the leg price.
            # Draft entries sell nothing; activation is a second
            # person, retirement keeps the row for the tickets and
            # quotas that named it.
            f"""
            CREATE TABLE fare_catalogue (
                {ms.CODE_PK}
                fare_code TEXT NOT NULL REFERENCES fare_products(code),
                title TEXT NOT NULL,
                {_CATALOGUE_CHANNEL}
                {_CATALOGUE_CLASS}
                valid_from TEXT NOT NULL, valid_to TEXT NOT NULL,
                advance_min_days INTEGER NOT NULL DEFAULT 0
                    CHECK (advance_min_days BETWEEN 0 AND 365),
                advance_max_days INTEGER NOT NULL DEFAULT 365
                    CHECK (advance_max_days BETWEEN 0 AND 365),
                {_bp("discount_bp")}
                refund_policy_code TEXT REFERENCES refund_policies(code),
                {_LIFECYCLE}
                approved_by TEXT,
                {ms.CREATED_BY_AT}
                CHECK (valid_to >= valid_from),
                CHECK (advance_max_days >= advance_min_days),
                CHECK (status = 'draft' OR approved_by IS NOT NULL)
            )
            """,
            "CREATE INDEX fare_catalogue_fare_idx ON fare_catalogue(fare_code, status)",
            (
                "CREATE INDEX fare_catalogue_validity_idx "
                "ON fare_catalogue(status, valid_from, valid_to)"
            ),
            # A dynamic pricing rule on one catalogue entry. The
            # kind says what the threshold measures -- load factor
            # for demand and peak, days of notice for advance --
            # and adjustment_bp is signed: a surcharge as the train
            # fills, a discount for buying early or travelling
            # off-peak. Priority orders application, lowest first;
            # the domain keeps active priorities unique per entry.
            f"""
            CREATE TABLE pricing_rules (
                {ms.REFERENCE_ID}
                {_CATALOGUE_FK}
                name TEXT NOT NULL,
                {_RULE_KIND}
                {_bp("threshold_bp")}
                adjustment_bp INTEGER NOT NULL
                    CHECK (adjustment_bp BETWEEN -9000 AND 20000),
                priority INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 999),
                {_RULE_STATUS}
                {ms.CREATED_BY_AT}
                CHECK (adjustment_bp <> 0)
            )
            """,
            (
                "CREATE INDEX pricing_rules_catalogue_idx "
                "ON pricing_rules(catalogue_code, status, priority)"
            ),
            # An advance-purchase quota: at most this many seats on
            # one service and class may be sold under this catalogue
            # entry, however much inventory remains. Sold is derived
            # from live tickets on the entry's fare, so a refund
            # hands the quota seat back without a counter to drift.
            f"""
            CREATE TABLE advance_quotas (
                {ms.REFERENCE_ID}
                {_CATALOGUE_FK}
                {ms.SERVICE_DAY}
                {ms.TRAVEL_CLASS}
                quota_seats INTEGER NOT NULL CHECK (quota_seats BETWEEN 0 AND 10000),
                {_QUOTA_STATUS}
                {ms.CREATED_BY_AT}
                UNIQUE (catalogue_code, service_code, service_date, travel_class)
            )
            """,
            (
                "CREATE INDEX advance_quotas_service_idx "
                "ON advance_quotas(service_code, service_date, travel_class)"
            ),
            # A corporate account: a company whose travellers charge
            # tickets to the house at a stated discount, inside a
            # credit limit, on stated terms. The optional freight
            # customer link is how charges reach an invoice: the
            # invoicing register already knows how to bill that
            # customer, so revenue management borrows it rather
            # than growing a second billing engine.
            f"""
            CREATE TABLE corporate_accounts (
                {ms.CODE_PK}
                name TEXT NOT NULL,
                {_bp("discount_bp")}
                {_money("credit_limit_cents")}
                terms_days INTEGER NOT NULL DEFAULT 30
                    CHECK (terms_days BETWEEN 0 AND 180),
                {_ACCOUNT_STATUS}
                freight_customer_code TEXT REFERENCES freight_customers(code),
                {ms.CREATED_BY_AT}
                CHECK (discount_bp <= 5000)
            )
            """,
            # One charge against a corporate account, usually for
            # one ticket. Pending charges count against the credit
            # limit; invoiced and paid charges name the freight
            # invoice carrying them, so the money is traceable from
            # traveller to bill to payment.
            f"""
            CREATE TABLE corporate_charges (
                {ms.REFERENCE_ID}
                {_ACCOUNT_FK}
                ticket_reference TEXT,
                amount_cents INTEGER NOT NULL
                    CHECK (amount_cents BETWEEN 1 AND 100000000),
                charged_on TEXT NOT NULL,
                {_CHARGE_STATUS}
                invoice_reference TEXT REFERENCES freight_invoices(reference),
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (status NOT IN ('invoiced', 'paid')
                    OR invoice_reference IS NOT NULL)
            )
            """,
            (
                "CREATE INDEX corporate_charges_account_idx "
                "ON corporate_charges(account_code, status, charged_on)"
            ),
            "CREATE INDEX corporate_charges_invoice_idx ON corporate_charges(invoice_reference)",
            # An operator sharing through-ticket revenue: the home
            # railway and the neighbours whose metals a through
            # ticket also rides. Agreements, not the operator row,
            # carry the share, because shares are renegotiated.
            f"""
            CREATE TABLE revenue_operators (
                {ms.CODE_PK}
                name TEXT NOT NULL,
                {_OPERATOR_STATUS}
                {ms.CREATED_END}
            )
            """,
            # One dated share agreement: this operator takes this
            # share of ticket revenue, network-wide or on one leg
            # when both stations are named. Active agreements
            # covering a period must sum to the whole; the domain
            # judges that when a run is built, the schema only
            # keeps each share sane.
            f"""
            CREATE TABLE allocation_agreements (
                {ms.REFERENCE_ID}
                {_OPERATOR_FK}
                origin_code TEXT REFERENCES stations(code),
                destination_code TEXT REFERENCES stations(code),
                share_bp INTEGER NOT NULL CHECK (share_bp BETWEEN 1 AND 10000),
                {_VALIDITY}
                {_AGREEMENT_STATUS}
                {ms.CREATED_BY_AT}
                CHECK (valid_to >= valid_from),
                CHECK (origin_code IS NULL OR destination_code IS NULL
                    OR origin_code <> destination_code)
            )
            """,
            (
                "CREATE INDEX allocation_agreements_operator_idx "
                "ON allocation_agreements(operator_code, status, valid_from, valid_to)"
            ),
            # One allocation run over one period: the total ticket
            # revenue judged, frozen with its lines. Approval is a
            # second person; settlement records that operators were
            # paid; a void run stays readable and pays nobody.
            f"""
            CREATE TABLE allocation_runs (
                {ms.REFERENCE_ID}
                {_PERIOD}
                {_money("total_cents")}
                {_RUN_STATUS}
                approved_by TEXT,
                settled_on TEXT,
                {ms.CREATED_BY_AT}
                CHECK (period_to >= period_from),
                CHECK (status NOT IN ('approved', 'settled')
                    OR approved_by IS NOT NULL),
                CHECK ((status = 'settled') = (settled_on IS NOT NULL))
            )
            """,
            (
                "CREATE INDEX allocation_runs_period_idx "
                "ON allocation_runs(period_from, period_to, status)"
            ),
            # One operator's frozen line in a run. Lines sum to the
            # run total exactly -- the domain gives the rounding
            # remainder to the largest share -- so settlement never
            # invents or loses a cent.
            f"""
            CREATE TABLE allocation_lines (
                {ms.ID_PK}
                run_id INTEGER NOT NULL
                    REFERENCES allocation_runs(id) ON DELETE CASCADE,
                {_OPERATOR_FK}
                share_bp INTEGER NOT NULL CHECK (share_bp BETWEEN 1 AND 10000),
                {_money("amount_cents")}
                UNIQUE (run_id, operator_code)
            )
            """,
            "CREATE INDEX allocation_lines_run_idx ON allocation_lines(run_id)",
            # A revenue forecast for one period on one stated basis,
            # with the confidence its author claims. Actuals are
            # derived from tickets whose service date falls in the
            # period, so accuracy is judged, never asserted.
            f"""
            CREATE TABLE revenue_forecasts (
                {ms.REFERENCE_ID}
                {_PERIOD}
                {_FORECAST_BASIS}
                expected_tickets INTEGER NOT NULL
                    CHECK (expected_tickets BETWEEN 0 AND 10000000),
                {_money("expected_cents")}
                {_bp("confidence_bp")}
                {_FORECAST_STATUS}
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (period_to >= period_from)
            )
            """,
            (
                "CREATE INDEX revenue_forecasts_period_idx "
                "ON revenue_forecasts(period_from, period_to, status)"
            ),
            # One fare-evasion survey: tickets checked and found
            # invalid, at one station or network-wide, priced at
            # the average fare evaded. Beside the inspection
            # register's own counts this estimates leakage; an
            # accepted survey is the figure management quotes, a
            # void one stays for audit.
            f"""
            CREATE TABLE evasion_surveys (
                {ms.REFERENCE_ID}
                surveyed_on TEXT NOT NULL,
                {ms.STATION_FK_NULL}
                checked_count INTEGER NOT NULL
                    CHECK (checked_count BETWEEN 1 AND 1000000),
                invalid_count INTEGER NOT NULL
                    CHECK (invalid_count BETWEEN 0 AND 1000000),
                average_fare_cents INTEGER NOT NULL
                    CHECK (average_fare_cents BETWEEN 0 AND 1000000),
                {_SURVEY_STATUS}
                {ms.NOTE}
                {ms.CREATED_BY_AT}
                CHECK (invalid_count <= checked_count)
            )
            """,
            "CREATE INDEX evasion_surveys_day_idx ON evasion_surveys(surveyed_on, status)",
            (
                "CREATE INDEX evasion_surveys_station_idx "
                "ON evasion_surveys(station_code, surveyed_on)"
            ),
        ),
    ),
)
