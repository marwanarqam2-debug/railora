"""Revenue handbook, desk shelf: the revenue desk's own craft.

Judgement the figures cannot make alone -- when to deepen a
discount, hold a cap, retire a rule, restate a forecast or
refuse a charge -- stated as working method beside the boards
and scenarios that inform each call.
"""

from __future__ import annotations

import railora.reference_table as reference_table
import railora.values as values

DESK_TOPICS: dict[str, values.Report] = reference_table.handbook_table(
    {
        "when_to_deepen_discount": (
            "When to deepen a discount",
            (
                "When elasticity at the stated depth earns and quota "
                "spill shows demand waiting. Deepening into a full "
                "train buys nothing but cheaper full trains."
            ),
            "revenue scenario-discount ADV21 --fare 8.80 "
            "--extra-discount-bp 500 --tickets 400 --elasticity-bp 12000",
        ),
        "when_to_hold_a_cap": (
            "When to hold a quota cap",
            (
                "When spill buys dearer seats and inventory protects "
                "late demand. Hold the cap and let the mix board "
                "prove the dearer sales happened."
            ),
            "revenue scenario-quota QTA1 --demand 160 --fare 8.80",
        ),
        "when_to_raise_a_cap": (
            "When to raise a quota cap",
            (
                "When spill leaves trains empty and sizing at target "
                "utilisation implies more seats. Raise by the "
                "implied change, not by enthusiasm."
            ),
            "revenue scenario-quota-sizing QTA1 --demand 120 --target-utilisation-bp 8000",
        ),
        "when_to_retire_a_rule": (
            "When to retire a pricing rule",
            (
                "When it never fires, always fires, or fires during "
                "disruption against the railway's name. Retirement "
                "keeps the row for audit; deletion would not."
            ),
            "revenue rule-board",
        ),
        "when_to_restate_a_forecast": (
            "When to restate a forecast",
            (
                "Before the period, on new evidence, superseding "
                "openly. After actuals arrive, restating is fitting "
                "and calibration will say so."
            ),
            "revenue forecast-calibration",
        ),
        "when_to_refuse_a_charge": (
            "When to refuse a corporate charge",
            (
                "Outside headroom, on a suspended account, or for a "
                "ticket already charged. Refusal names the rule so "
                "the account holder can cure it."
            ),
            "revenue scenario-corporate ACME --extra 1250.00",
        ),
        "when_to_suspend_an_account": (
            "When to suspend a corporate account",
            (
                "Ageing beyond terms with exposure concentrated. "
                "Suspension stops new charges without touching "
                "money owed or its invoice path."
            ),
            "revenue concentration-board",
        ),
        "when_to_shift_shares": (
            "When to propose a share shift",
            (
                "When leg traffic or costs moved and deltas are "
                "priced for every counterparty. A shift argued "
                "without its delta column is an ambush."
            ),
            "revenue scenario-allocation --total 50000.00 --shift-bp 500 --on 2027-02-01",
        ),
        "when_to_survey_again": (
            "When to survey evasion again",
            (
                "When inspection changed, fares changed, or the last "
                "accepted survey aged past the decision it informs. "
                "Leakage estimates expire like evidence does."
            ),
            "revenue surveys --status accepted",
        ),
        "when_to_publish_a_policy": (
            "When to publish a new refund policy",
            (
                "When the retained curve's cliff draws complaints or "
                "gives revenue away. New promise, new policy; "
                "active ladders never edit under sold tickets."
            ),
            "revenue scenario-refund FLEX --amount 42.00 --hours 96,72,48,24,0",
        ),
        "when_to_open_a_channel": (
            "When to open a managed channel",
            (
                "When the channel board shows passengers offered "
                "nothing managed there. Draft, point at policy, "
                "second-person activate before announcing."
            ),
            "revenue channel-board --on 2027-02-01",
        ),
        "when_to_reward_members": (
            "When to reward loyalty members",
            (
                "When rewarded tiers exist without rules, or rules "
                "exist without rewarded members. Size the offer to "
                "its audience from the member board."
            ),
            "revenue member-board --on 2027-02-01",
        ),
        "when_to_trust_elasticity": (
            "When to trust an elasticity claim",
            (
                "When it was measured on this leg and fare, not "
                "borrowed from another market. Break-even states "
                "how wrong the claim may be before it costs."
            ),
            "revenue scenario-breakeven --price-change-bp 1000",
        ),
        "when_to_check_the_contract": (
            "When to check the snapshot contract",
            (
                "Before every handover and after every schema "
                "change. Violations by register, row and field are "
                "cheaper here than in a counterparty's import."
            ),
            "revenue contract-check",
        ),
    }
)
