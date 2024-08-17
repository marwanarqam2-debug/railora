"""Revenue glossary, desk shelf: judgement words at the revenue desk.

Deepen, hold, raise, retire, restate, refuse, suspend -- the
verbs of revenue judgement, pinned to the figures that prompt
each one so decisions can be audited against their evidence.
"""

from __future__ import annotations

from railora import reference_table, values

DESK_TERMS: dict[str, values.Report] = reference_table.glossary_table(
    {
        "deepening": (
            "deepening",
            (
                "Increasing a catalogue discount further, judged from the fare passengers pay now."
            ),
        ),
        "holding_a_cap": (
            "holding a cap",
            (
                "Keeping a quota where spill buys dearer seats instead of leaving trains empty."
            ),
        ),
        "raising_a_cap": (
            "raising a cap",
            (
                "Increasing quota seats by the sizing change implied at target utilisation."
            ),
        ),
        "retiring_a_rule": (
            "retiring a rule",
            (
                "Ending a pricing rule's life while keeping its row for audit and quote history."
            ),
        ),
        "restating_a_forecast": (
            "restating a forecast",
            (
                "Superseding openly before the period on new evidence; after actuals it is fitting."
            ),
        ),
        "refusing_a_charge": (
            "refusing a charge",
            (
                "Declining outside headroom, on suspension, or "
                "for a ticket already charged, rule named."
            ),
        ),
        "suspending_an_account": (
            "suspending an account",
            (
                "Stopping new charges while exposure and its invoice path remain exactly as owed."
            ),
        ),
        "shifting_shares": (
            "shifting shares",
            (
                "Moving basis points between operators with every counterparty delta priced."
            ),
        ),
        "resurveying": (
            "resurveying",
            (
                "Measuring evasion again when inspection, fares "
                "or the decision outgrew the last survey."
            ),
        ),
        "publishing_a_policy": (
            "publishing a policy",
            (
                "Activating a new refund ladder by second person; "
                "old promises stay frozen for old tickets."
            ),
        ),
        "opening_a_channel": (
            "opening a channel",
            (
                "Drafting and activating entries where passengers were offered nothing managed."
            ),
        ),
        "rewarding_members": (
            "rewarding members",
            (
                "Sizing loyalty rules to rewarded tiers, or tiers to the rules already promised."
            ),
        ),
        "trusting_elasticity": (
            "trusting elasticity",
            (
                "Believing a demand claim measured on this leg and fare, bounded by break-even."
            ),
        ),
        "desk_judgement": (
            "desk judgement",
            (
                "The call figures inform but cannot make: "
                "deepen, hold, raise, retire, restate, refuse."
            ),
        ),
    }
)
