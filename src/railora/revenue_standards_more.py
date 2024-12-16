"""Revenue standards, second shelf: judgement and desk standards.

Board, scenario, link, counterparty, season, training and
governance standards read back from domain constants, merged
into the reference serving beside the first shelf.
"""

from __future__ import annotations

import railora.values as values
from railora.revenue_glossary import GLOSSARY
from railora.revenue_handbook import HANDBOOK


def more_standards() -> dict[str, values.Report]:
    """Second-shelf standards, merged by the reference module."""
    return {
        "scenario_partial": {
            "standard": "scenario partial answers",
            "value": "costs, spills, exceeds or disagrees",
            "unit": "report",
            "note": "partial names the work, not a fault",
        },
        "link_partial": {
            "standard": "link partial answers",
            "value": "inactive member, disagreed quota, split party",
            "unit": "report",
            "note": "links judge the passenger's actual options",
        },
        "board_partial": {
            "standard": "board partial answers",
            "value": "work found on that board",
            "unit": "report",
            "note": "each board prompts its own act",
        },
        "digest_partial": {
            "standard": "digest partial answer",
            "value": "attention list non-empty",
            "unit": "report",
            "note": "work the list top to bottom",
        },
        "trend_partial": {
            "standard": "trend partial answer",
            "value": "a month retained nothing",
            "unit": "report",
            "note": "incomplete picture, complete arithmetic",
        },
        "snapshot_partial": {
            "standard": "snapshot partial answer",
            "value": "contract violations stand",
            "unit": "report",
            "note": "violations by register, row and field",
        },
        "quote_partial": {
            "standard": "quote partial answer",
            "value": "a bound bound or load unjudged",
            "unit": "report",
            "note": "steps state which and why",
        },
        "ladder_partial": {
            "standard": "ladder partial answer",
            "value": "price curve not monotonic",
            "unit": "report",
            "note": "check before passengers meet it",
        },
        "statement_partial": {
            "standard": "statement partial answer",
            "value": "charges ageing past terms",
            "unit": "report",
            "note": "billing work named before month end",
        },
        "preview_partial": {
            "standard": "preview partial answer",
            "value": "shares short of the whole",
            "unit": "report",
            "note": "shortfall named, nothing frozen",
        },
        "calibration_partial": {
            "standard": "calibration partial answer",
            "value": "a forecast miscalibrated beyond 1000bp",
            "unit": "report",
            "note": "mean gap measures optimism",
        },
        "concentration_partial": {
            "standard": "concentration partial answer",
            "value": "suspended exposure stands",
            "unit": "report",
            "note": "largest holder named beside it",
        },
        "channel_partial": {
            "standard": "channel partial answer",
            "value": "a channel has no live entry",
            "unit": "report",
            "note": "successor drafting is the act prompted",
        },
        "member_partial": {
            "standard": "member partial answer",
            "value": "rewarded members and rules disagree",
            "unit": "report",
            "note": "audience and offer sized together",
        },
        "desk_deepen": {
            "standard": "deepening a discount",
            "value": "elasticity earns and spill waits",
            "unit": "judgement",
            "note": "deepening into a full train buys nothing",
        },
        "desk_hold_cap": {
            "standard": "holding a quota cap",
            "value": "spill buys dearer seats",
            "unit": "judgement",
            "note": "mix board proves dearer sales happened",
        },
        "desk_raise_cap": {
            "standard": "raising a quota cap",
            "value": "sizing implies more seats",
            "unit": "judgement",
            "note": "raise by implied change, not enthusiasm",
        },
        "desk_retire_rule": {
            "standard": "retiring a pricing rule",
            "value": "never fires, always fires, or harms",
            "unit": "judgement",
            "note": "retirement keeps the row for audit",
        },
        "desk_restate": {
            "standard": "restating a forecast",
            "value": "before the period, superseding openly",
            "unit": "judgement",
            "note": "after actuals, calibration calls it fitting",
        },
        "desk_refuse_charge": {
            "standard": "refusing a corporate charge",
            "value": "headroom, suspension, duplicate ticket",
            "unit": "judgement",
            "note": "refusal names the rule to cure",
        },
        "desk_suspend": {
            "standard": "suspending an account",
            "value": "ageing concentrated exposure",
            "unit": "judgement",
            "note": "new charges stop, owed money untouched",
        },
        "desk_shift_shares": {
            "standard": "shifting allocation shares",
            "value": "deltas priced for every counterparty",
            "unit": "judgement",
            "note": "a shift without deltas is an ambush",
        },
        "desk_resurvey": {
            "standard": "resurveying evasion",
            "value": "inspection, fares or decision changed",
            "unit": "judgement",
            "note": "leakage estimates expire like evidence",
        },
        "desk_publish_policy": {
            "standard": "publishing a refund policy",
            "value": "cliff draws complaints or gives away",
            "unit": "judgement",
            "note": "new promise, new policy, old frozen",
        },
        "desk_open_channel": {
            "standard": "opening a managed channel",
            "value": "passengers offered nothing managed",
            "unit": "judgement",
            "note": "draft, policy, second-person activation",
        },
        "desk_reward_members": {
            "standard": "rewarding loyalty members",
            "value": "audience and offer sized together",
            "unit": "judgement",
            "note": "member board names either gap",
        },
        "desk_trust_elasticity": {
            "standard": "trusting elasticity",
            "value": "measured on this leg and fare",
            "unit": "judgement",
            "note": "break-even bounds how wrong it may be",
        },
        "desk_check_contract": {
            "standard": "checking the snapshot contract",
            "value": "before handover, after schema change",
            "unit": "judgement",
            "note": "violations cheaper here than downstream",
        },
        "desk_daily_routine": {
            "standard": "daily revenue routine",
            "value": "digest, quota, corporate, expiry, drafts",
            "unit": "judgement",
            "note": "today's work named in order",
        },
        "desk_month_close": {
            "standard": "month-end revenue close",
            "value": "mix, yield, trend, digest, preview",
            "unit": "judgement",
            "note": "close signs figures boards showed",
        },
        "season_advance": {
            "standard": "advance sales season",
            "value": "quota caps protect late demand",
            "unit": "season",
            "note": "fare calendars show waiting cost",
        },
        "season_peak": {
            "standard": "peak season surcharges",
            "value": "demand and peak rules inside ceiling",
            "unit": "season",
            "note": "ladders monotonic before season opens",
        },
        "season_quiet": {
            "standard": "quiet month discounts",
            "value": "offpeak rules at stated elasticity",
            "unit": "season",
            "note": "empty seats earn nothing",
        },
        "season_settlement": {
            "standard": "monthly settlement rhythm",
            "value": "preview, build, approve, settle dated",
            "unit": "season",
            "note": "counterparties plan cash from frozen lines",
        },
        "season_forecast": {
            "standard": "seasonal forecast basis",
            "value": "last year shape claimed openly",
            "unit": "season",
            "note": "calibration judges repetition",
        },
        "season_renewal": {
            "standard": "season pass renewal",
            "value": "break-even against weekly rhythm",
            "unit": "season",
            "note": "passes nobody beats are repriced",
        },
        "season_expiry": {
            "standard": "points and entry expiry",
            "value": "thirty-day warnings before lapse",
            "unit": "season",
            "note": "successors drafted in time",
        },
        "season_survey": {
            "standard": "evasion survey season",
            "value": "after inspection or fare changes",
            "unit": "season",
            "note": "accepted before quoted",
        },
        "season_refund_peak": {
            "standard": "refund peak after disruption",
            "value": "exposure stated as liability",
            "unit": "season",
            "note": "rungs quoted, not sympathy",
        },
        "season_year_close": {
            "standard": "year-end revenue close",
            "value": "boards gathered once and signed",
            "unit": "season",
            "note": "figures shown all year",
        },
        "season_successor": {
            "standard": "new year catalogue",
            "value": "channels covered before lapse",
            "unit": "season",
            "note": "no channel starts unmanaged",
        },
        "season_holiday_group": {
            "standard": "school holiday groups",
            "value": "quota judged whole for parties",
            "unit": "season",
            "note": "split parties hear before payment",
        },
        "season_corporate_close": {
            "standard": "corporate year end",
            "value": "ageing and concentration together",
            "unit": "season",
            "note": "suspended exposure named",
        },
        "season_timetable": {
            "standard": "timetable change season",
            "value": "quotas, validity, loads judged first",
            "unit": "season",
            "note": "passengers meet checked prices",
        },
        "counterparty_shares": {
            "standard": "stating shares to operators",
            "value": "scope, validity, basis points together",
            "unit": "counterparty",
            "note": "overlap refusals keep statements clear",
        },
        "counterparty_deltas": {
            "standard": "pricing a share change",
            "value": "deltas sum to zero, priced first",
            "unit": "counterparty",
            "note": "no delta discovered afterwards",
        },
        "counterparty_preview": {
            "standard": "previewing settlement together",
            "value": "same agreements, same retained revenue",
            "unit": "counterparty",
            "note": "lines visible before freezing",
        },
        "counterparty_trace": {
            "standard": "tracing payment to lines",
            "value": "frozen lines run by run",
            "unit": "counterparty",
            "note": "never recomputed after the fact",
        },
        "counterparty_retained": {
            "standard": "explaining retained base",
            "value": "what refunds kept, not gross sales",
            "unit": "counterparty",
            "note": "same definition every month",
        },
        "counterparty_statement": {
            "standard": "statement honesty",
            "value": "exposure, headroom, ageing, links",
            "unit": "counterparty",
            "note": "disputes from visible figures",
        },
        "counterparty_limit": {
            "standard": "fitting limits openly",
            "value": "history times cover days",
            "unit": "counterparty",
            "note": "round numbers defended by habit lose",
        },
        "counterparty_suspension": {
            "standard": "suspension without surprise",
            "value": "ageing read before suspension",
            "unit": "counterparty",
            "note": "owed money continues as stated",
        },
        "counterparty_invoice": {
            "standard": "invoice link discipline",
            "value": "charges ride linked freight invoice",
            "unit": "counterparty",
            "note": "paid follows invoice only",
        },
        "counterparty_forecast": {
            "standard": "sharing forecasts",
            "value": "basis and confidence published first",
            "unit": "counterparty",
            "note": "calibration shared with claim",
        },
        "counterparty_survey": {
            "standard": "sharing evasion surveys",
            "value": "accepted, leakage labelled estimate",
            "unit": "counterparty",
            "note": "recovery beside leakage always",
        },
        "counterparty_contract": {
            "standard": "contract for counterparties",
            "value": "schema published, drift guarded",
            "unit": "counterparty",
            "note": "consumers validate their side",
        },
        "handbook_topics": {
            "standard": "revenue handbook topics",
            "value": len(HANDBOOK),
            "unit": "topics",
            "note": "guidance served from the same constants the domain enforces",
        },
        "glossary_terms": {
            "standard": "revenue glossary terms",
            "value": len(GLOSSARY),
            "unit": "terms",
            "note": "each term pinned to the meaning the code enforces",
        },
    }
