"""Network capacity and timetable planning: one import surface.

Profiles and the planning standard live in
:mod:`railora.capacity_profiles`; utilisation and headway
measurement in :mod:`railora.capacity_utilisation`; path
requests, allocations, robustness, enhancements and boards in
their sibling modules. This facade re-exports the profile and
measurement names so callers state ``capacity.`` once and the
split stays an implementation detail.
"""

from __future__ import annotations
