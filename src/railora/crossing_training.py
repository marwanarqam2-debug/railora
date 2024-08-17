"""Crossing competence: who may do what, and how often they prove it.

Attendants, inspectors, assessors and signallers each carry a
different part of crossing safety, and competence lapses quietly
between incidents. This module states the roles, the refresher
interval for each, the exercises that keep degraded working
familiar, and the supervision expected after a near miss or a
long absence, so rostering can check a name against a standard
instead of against memory.
"""

from __future__ import annotations

from railora import values

# role -> (refresher months, supervised shifts, duties, lapse consequence)
_ROLES: dict[str, tuple[int, int, str, str]] = {
    "attendant": (
        12,
        2,
        (
            "protect the road at a degraded or blind crossing, stop road traffic, "
            "communicate with the signaller, record times and misuse"
        ),
        "may not be rostered alone at a degraded crossing until refreshed and supervised again",
    ),
    "inspector": (
        24,
        4,
        (
            "walk crossings and lineside stretches to checklist, grade condition "
            "honestly, measure sighting and vegetation, set remedial dates"
        ),
        (
            "inspections require countersignature by a current inspector until re- "
            "assessed in the field"
        ),
    ),
    "assessor": (
        24,
        3,
        (
            "measure sight distance and traffic, score exposure and history, set "
            "bands and review clocks, write recommendations that can be funded"
        ),
        (
            "assessments are peer-reviewed before issue until two consecutive "
            "assessments pass without correction"
        ),
    ),
    "signaller": (
        12,
        2,
        (
            "set routes over crossings knowing their state, apply degraded working, "
            "caution trains where the road is unprotected, log decisions"
        ),
        (
            "works under supervision on sections with degraded crossings until "
            "route-watch exercises are re-passed"
        ),
    ),
    "lineside_operative": (
        12,
        2,
        (
            "cut vegetation inside sighting triangles, repair fencing and gates, "
            "clear flangeways and surfaces, complete remedial work to date"
        ),
        (
            "works only in a supervised gang until fencing and vegetation standards "
            "are re-briefed and observed"
        ),
    ),
    "proposal_author": (
        36,
        1,
        (
            "price closure and upgrade proposals, state cost and annual benefit "
            "honestly, discount the portfolio, price road diversion time"
        ),
        "proposals require a current author as co-signer until finance review is re-passed",
    ),
    "auditor": (
        24,
        2,
        (
            "work cross-register findings to the underlying record, escalate stale "
            "critical events, confirm reviews and proposals exist where bands "
            "demand them"
        ),
        (
            "audit reports are countersigned until a full audit cycle is completed "
            "without missed findings"
        ),
    ),
    "emergency_liaison": (
        12,
        1,
        (
            "keep emergency access routes current, brief ambulance and fire "
            "contacts on closures and possessions, price emergency delay in "
            "proposals"
        ),
        "may not sign off closure or possession road arrangements until contacts are re-verified",
    ),
}

# exercise -> (interval months, scenario, pass standard)
_EXERCISES: dict[str, tuple[int, str, str]] = {
    "barrier_failure_night": (
        12,
        (
            "barrier machine fails at night in rain with road traffic queueing and "
            "a train approaching the section"
        ),
        (
            "attendant posted, signaller informed, degraded working stated in words "
            "a relief could act on, event recorded with times"
        ),
    ),
    "fog_passive_crossing": (
        12,
        (
            "fog closes sighting at a passive crossing below half of required while "
            "school traffic crosses"
        ),
        (
            "crossing treated as blind, attendant advised and rostered with relief, "
            "weather watch read beside route watch"
        ),
    ),
    "misuse_peak_hour": (
        24,
        "drivers zigzag barriers at the evening peak and a cyclist ducks the skirt",
        (
            "misuse recorded by time and kind, peak hour identified from the "
            "profile, enforcement or education aimed at that hour"
        ),
    ),
    "livestock_on_line": (
        12,
        "sheep enter through slack fencing beside a crossing during lambing",
        (
            "report at measured position, fencing inspected both sides of the gap, "
            "remedial date in days not months"
        ),
    ),
    "possession_road_closure": (
        24,
        "possession isolates barriers on a busy road while emergency access must be maintained",
        (
            "vehicles affected estimated, diversion signing expected, attendant at "
            "passive or degraded crossings, emergency route stated"
        ),
    ),
    "near_miss_investigation": (
        24,
        (
            "a near miss is reported by a driver and the crossing history shows "
            "repeated misuse at the same hour"
        ),
        (
            "event major by floor, incident linked, assessment refreshed, "
            "recommendation and proposal follow in that order"
        ),
    ),
    "vegetation_blinding": (
        12,
        "spring growth closes the sighting triangle at a passive crossing between inspections",
        (
            "inspection names the crossing inside the stretch, remedial date set by "
            "grade, clearance standard cited for approach speed"
        ),
    ),
    "power_failure": (
        12,
        (
            "mains power fails at an active crossing and batteries carry lights and "
            "bells for a limited time"
        ),
        (
            "kit failure recorded, degraded working stated, crossing degraded until "
            "power and kit are both proven again"
        ),
    ),
    "school_run_hotspot": (
        12,
        (
            "children shortcut the cess beside a school at "
            "morning peak and a gate is found latched open"
        ),
        (
            "fence and gate walked before report closure, "
            "hotspot ranked above quieter country hotspots, "
            "education aimed at the peak hour"
        ),
    ),
    "harvest_machinery": (
        12,
        (
            "a combine and long trailer use an accommodation crossing at walking pace during harvest"
        ),
        (
            "gate condition recorded, sighting judged for "
            "slow machinery, closure time priced at tractor "
            "pace rather than car pace"
        ),
    ),
    "ice_flangeway": (
        12,
        (
            "ice closes flangeways and road braking distances double on a hill passive crossing"
        ),
        (
            "obstruction events recorded, lenses checked "
            "after freezing fog, attendant prioritised to "
            "degraded crossings first"
        ),
    ),
    "road_diversion": (
        24,
        (
            "road works divert buses over a farm crossing for six weeks, doubling the traffic moment"
        ),
        (
            "re-assessment with diverted count stated, "
            "protection standard compared, attendant at "
            "school peaks while diversion lasts"
        ),
    ),
}


def training_roles() -> list[str]:
    """Competence roles stated, alphabetical for stable answers."""
    return sorted(_ROLES)


def role_standard(role: str) -> values.Report:
    """Refresher, supervision and duties for one crossing role."""
    chosen = values.require_choice(role, tuple(_ROLES), field="training role")
    months, shifts, duties, lapse = _ROLES[chosen]
    return {
        "role": chosen,
        "refresher_months": months,
        "supervised_shifts": shifts,
        "duties": duties,
        "lapse_consequence": lapse,
    }


def refresher_due(role: str, last_refresher_on: str, on_date: str) -> values.Report:
    """Whether a role refresher is due, judged by stated interval."""
    standard = role_standard(role)
    last = values.parse_date(last_refresher_on, field="last_refresher_on")
    judged = values.judged_day(on_date)
    months = int(str(standard["refresher_months"]))
    due_year = last.year + (last.month - 1 + months) // 12
    due_month = (last.month - 1 + months) % 12 + 1
    due_day = min(last.day, 28)
    due = f"{due_year:04d}-{due_month:02d}-{due_day:02d}"
    return {
        "role": role,
        "last_refresher_on": last.isoformat(),
        "refresher_months": months,
        "due_on": due,
        "due": judged >= due,
        "supervised_shifts": standard["supervised_shifts"],
    }


def exercise_standard(exercise: str) -> values.Report:
    """Scenario and pass standard for one competence exercise."""
    chosen = values.require_choice(exercise, tuple(_EXERCISES), field="exercise")
    months, scenario, pass_standard = _EXERCISES[chosen]
    return {
        "exercise": chosen,
        "interval_months": months,
        "scenario": scenario,
        "pass_standard": pass_standard,
    }


def training_summary() -> values.Report:
    """Every role and exercise in one answer for rostering."""
    return {
        "roles": [role_standard(role) for role in training_roles()],
        "exercises": [exercise_standard(name) for name in sorted(_EXERCISES)],
        "role_count": len(_ROLES),
        "exercise_count": len(_EXERCISES),
    }
