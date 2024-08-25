"""Fare catalogue and refund/exchange policies: the facade.

Policies and their arithmetic live in
:mod:`railora.revenue_policies`, catalogue entries in
:mod:`railora.revenue_catalogue`; this module re-exports both
so every caller keeps one import surface. Dynamic pricing,
quotas, corporate accounts, allocation and boards live in the
sibling revenue modules. Money is integer USD cents and every
share integer basis points.
"""

from __future__ import annotations

from railora.revenue_catalogue import CatalogueDraft as CatalogueDraft
from railora.revenue_catalogue import CatalogueEntry as CatalogueEntry
from railora.revenue_catalogue import catalogue_code_or_none as catalogue_code_or_none
from railora.revenue_catalogue import create_entry as create_entry
from railora.revenue_catalogue import eligibility_reasons as eligibility_reasons
from railora.revenue_catalogue import get_entry as get_entry
from railora.revenue_catalogue import list_entries as list_entries
from railora.revenue_catalogue import set_entry_status as set_entry_status
from railora.revenue_entry_detail import entry_detail as entry_detail
from railora.revenue_policies import CHANNELS as CHANNELS
from railora.revenue_policies import CLASS_SCOPES as CLASS_SCOPES
from railora.revenue_policies import LIFECYCLE_STATUSES as LIFECYCLE_STATUSES
from railora.revenue_policies import MAX_ADVANCE_DAYS as MAX_ADVANCE_DAYS
from railora.revenue_policies import MAX_DISCOUNT_BP as MAX_DISCOUNT_BP
from railora.revenue_policies import MAX_TIER_HOURS as MAX_TIER_HOURS
from railora.revenue_policies import PolicyTier as PolicyTier
from railora.revenue_policies import RefundPolicy as RefundPolicy
from railora.revenue_policies import add_tier as add_tier
from railora.revenue_policies import adjusted_cents as adjusted_cents
from railora.revenue_policies import create_policy as create_policy
from railora.revenue_policies import get_policy as get_policy
from railora.revenue_policies import list_policies as list_policies
from railora.revenue_policies import list_tiers as list_tiers
from railora.revenue_policies import policy_code_or_none as policy_code_or_none
from railora.revenue_policies import refund_quote as refund_quote
from railora.revenue_policies import set_policy_status as set_policy_status
from railora.revenue_policies import share_cents as share_cents
from railora.revenue_policies import tier_for_hours as tier_for_hours
