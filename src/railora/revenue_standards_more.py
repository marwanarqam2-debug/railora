"""Revenue standards, second shelf: judgement and desk standards.

Board, scenario, link, counterparty, season, training and
governance standards read back from domain constants, merged
into the reference serving beside the first shelf.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values
from railora.revenue_glossary import GLOSSARY
from railora.revenue_handbook import HANDBOOK


def more_standards() -> dict[str, values.Report]:
    """Second-shelf standards, merged by the reference module."""
    return reference_table.standards_table(
        {
            "scenario_partial": (
                "scenario partial answers",
                "costs, spills, exceeds or disagrees",
                "report",
                "partial names the work, not a fault",
            ),
            "link_partial": (
                "link partial answers",
                "inactive member, disagreed quota, split party",
                "report",
                "links judge the passenger's actual options",
            ),
            "board_partial": (
                "board partial answers",
                "work found on that board",
                "report",
                "each board prompts its own act",
            ),
            "digest_partial": (
                "digest partial answer",
                "attention list non-empty",
                "report",
                "work the list top to bottom",
            ),
            "trend_partial": (
                "trend partial answer",
                "a month retained nothing",
                "report",
                "incomplete picture, complete arithmetic",
            ),
            "snapshot_partial": (
                "snapshot partial answer",
                "contract violations stand",
                "report",
                "violations by register, row and field",
            ),
            "quote_partial": (
                "quote partial answer",
                "a bound bound or load unjudged",
                "report",
                "steps state which and why",
            ),
            "ladder_partial": (
                "ladder partial answer",
                "price curve not monotonic",
                "report",
                "check before passengers meet it",
            ),
            "statement_partial": (
                "statement partial answer",
                "charges ageing past terms",
                "report",
                "billing work named before month end",
            ),
            "preview_partial": (
                "preview partial answer",
                "shares short of the whole",
                "report",
                "shortfall named, nothing frozen",
            ),
            "calibration_partial": (
                "calibration partial answer",
                "a forecast miscalibrated beyond 1000bp",
                "report",
                "mean gap measures optimism",
            ),
            "concentration_partial": (
                "concentration partial answer",
                "suspended exposure stands",
                "report",
                "largest holder named beside it",
            ),
            "channel_partial": (
                "channel partial answer",
                "a channel has no live entry",
                "report",
                "successor drafting is the act prompted",
            ),
            "member_partial": (
                "member partial answer",
                "rewarded members and rules disagree",
                "report",
                "audience and offer sized together",
            ),
            "desk_deepen": (
                "deepening a discount",
                "elasticity earns and spill waits",
                "judgement",
                "deepening into a full train buys nothing",
            ),
            "desk_hold_cap": (
                "holding a quota cap",
                "spill buys dearer seats",
                "judgement",
                "mix board proves dearer sales happened",
            ),
            "desk_raise_cap": (
                "raising a quota cap",
                "sizing implies more seats",
                "judgement",
                "raise by implied change, not enthusiasm",
            ),
            "desk_retire_rule": (
                "retiring a pricing rule",
                "never fires, always fires, or harms",
                "judgement",
                "retirement keeps the row for audit",
            ),
            "desk_restate": (
                "restating a forecast",
                "before the period, superseding openly",
                "judgement",
                "after actuals, calibration calls it fitting",
            ),
            "desk_refuse_charge": (
                "refusing a corporate charge",
                "headroom, suspension, duplicate ticket",
                "judgement",
                "refusal names the rule to cure",
            ),
            "desk_suspend": (
                "suspending an account",
                "ageing concentrated exposure",
                "judgement",
                "new charges stop, owed money untouched",
            ),
            "desk_shift_shares": (
                "shifting allocation shares",
                "deltas priced for every counterparty",
                "judgement",
                "a shift without deltas is an ambush",
            ),
            "desk_resurvey": (
                "resurveying evasion",
                "inspection, fares or decision changed",
                "judgement",
                "leakage estimates expire like evidence",
            ),
            "desk_publish_policy": (
                "publishing a refund policy",
                "cliff draws complaints or gives away",
                "judgement",
                "new promise, new policy, old frozen",
            ),
            "desk_open_channel": (
                "opening a managed channel",
                "passengers offered nothing managed",
                "judgement",
                "draft, policy, second-person activation",
            ),
            "desk_reward_members": (
                "rewarding loyalty members",
                "audience and offer sized together",
                "judgement",
                "member board names either gap",
            ),
            "desk_trust_elasticity": (
                "trusting elasticity",
                "measured on this leg and fare",
                "judgement",
                "break-even bounds how wrong it may be",
            ),
            "desk_check_contract": (
                "checking the snapshot contract",
                "before handover, after schema change",
                "judgement",
                "violations cheaper here than downstream",
            ),
            "desk_daily_routine": (
                "daily revenue routine",
                "digest, quota, corporate, expiry, drafts",
                "judgement",
                "today's work named in order",
            ),
            "desk_month_close": (
                "month-end revenue close",
                "mix, yield, trend, digest, preview",
                "judgement",
                "close signs figures boards showed",
            ),
            "season_advance": (
                "advance sales season",
                "quota caps protect late demand",
                "season",
                "fare calendars show waiting cost",
            ),
            "season_peak": (
                "peak season surcharges",
                "demand and peak rules inside ceiling",
                "season",
                "ladders monotonic before season opens",
            ),
            "season_quiet": (
                "quiet month discounts",
                "offpeak rules at stated elasticity",
                "season",
                "empty seats earn nothing",
            ),
            "season_settlement": (
                "monthly settlement rhythm",
                "preview, build, approve, settle dated",
                "season",
                "counterparties plan cash from frozen lines",
            ),
            "season_forecast": (
                "seasonal forecast basis",
                "last year shape claimed openly",
                "season",
                "calibration judges repetition",
            ),
            "season_renewal": (
                "season pass renewal",
                "break-even against weekly rhythm",
                "season",
                "passes nobody beats are repriced",
            ),
            "season_expiry": (
                "points and entry expiry",
                "thirty-day warnings before lapse",
                "season",
                "successors drafted in time",
            ),
            "season_survey": (
                "evasion survey season",
                "after inspection or fare changes",
                "season",
                "accepted before quoted",
            ),
            "season_refund_peak": (
                "refund peak after disruption",
                "exposure stated as liability",
                "season",
                "rungs quoted, not sympathy",
            ),
            "season_year_close": (
                "year-end revenue close",
                "boards gathered once and signed",
                "season",
                "figures shown all year",
            ),
            "season_successor": (
                "new year catalogue",
                "channels covered before lapse",
                "season",
                "no channel starts unmanaged",
            ),
            "season_holiday_group": (
                "school holiday groups",
                "quota judged whole for parties",
                "season",
                "split parties hear before payment",
            ),
            "season_corporate_close": (
                "corporate year end",
                "ageing and concentration together",
                "season",
                "suspended exposure named",
            ),
            "season_timetable": (
                "timetable change season",
                "quotas, validity, loads judged first",
                "season",
                "passengers meet checked prices",
            ),
            "counterparty_shares": (
                "stating shares to operators",
                "scope, validity, basis points together",
                "counterparty",
                "overlap refusals keep statements clear",
            ),
            "counterparty_deltas": (
                "pricing a share change",
                "deltas sum to zero, priced first",
                "counterparty",
                "no delta discovered afterwards",
            ),
            "counterparty_preview": (
                "previewing settlement together",
                "same agreements, same retained revenue",
                "counterparty",
                "lines visible before freezing",
            ),
            "counterparty_trace": (
                "tracing payment to lines",
                "frozen lines run by run",
                "counterparty",
                "never recomputed after the fact",
            ),
            "counterparty_retained": (
                "explaining retained base",
                "what refunds kept, not gross sales",
                "counterparty",
                "same definition every month",
            ),
            "counterparty_statement": (
                "statement honesty",
                "exposure, headroom, ageing, links",
                "counterparty",
                "disputes from visible figures",
            ),
            "counterparty_limit": (
                "fitting limits openly",
                "history times cover days",
                "counterparty",
                "round numbers defended by habit lose",
            ),
            "counterparty_suspension": (
                "suspension without surprise",
                "ageing read before suspension",
                "counterparty",
                "owed money continues as stated",
            ),
            "counterparty_invoice": (
                "invoice link discipline",
                "charges ride linked freight invoice",
                "counterparty",
                "paid follows invoice only",
            ),
            "counterparty_forecast": (
                "sharing forecasts",
                "basis and confidence published first",
                "counterparty",
                "calibration shared with claim",
            ),
            "counterparty_survey": (
                "sharing evasion surveys",
                "accepted, leakage labelled estimate",
                "counterparty",
                "recovery beside leakage always",
            ),
            "counterparty_contract": (
                "contract for counterparties",
                "schema published, drift guarded",
                "counterparty",
                "consumers validate their side",
            ),
            "handbook_topics": (
                "revenue handbook topics",
                len(HANDBOOK),
                "topics",
                "guidance served from the same constants the domain enforces",
            ),
            "glossary_terms": (
                "revenue glossary terms",
                len(GLOSSARY),
                "terms",
                "each term pinned to the meaning the code enforces",
            ),
        }
    )
