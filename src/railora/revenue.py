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
