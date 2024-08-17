"""Station readiness: every station's day, ranked by what needs doing.

The area manager's page, one level above the station-day digest.
Each station is judged on the same evidence -- coverage gaps, held
trains, critical crowds, open cases, crowd-risk gates, uncorrected
information, drill state -- and ranked by attention count, so the
station needing a decision first leads the list. A station with no
attention items is ready, and says so plainly instead of hiding
behind an average.
"""

from __future__ import annotations

from railora import network, station_digest, values
from railora.store import Store
from railora.values import parse_date


def _readiness_band(attention_count: int) -> str:
    if attention_count == 0:
        return "ready"
    if attention_count <= 2:
        return "watch"
    if attention_count <= 5:
        return "strained"
    return "critical"


def station_readiness(store: Store, on_date: str) -> values.Report:
    """All stations ranked by attention items on one day, worst first."""
    day = parse_date(on_date, field="date").isoformat()
    readiness_entries: list[values.Report] = []
    for station in network.list_stations(store):
        digest = station_digest.station_day_digest(store, station.code, day)
        attention = digest["attention"] if isinstance(digest["attention"], list) else []
        readiness_entries.append(
            {
                "station": station.code,
                "name": station.name,
                "band": _readiness_band(len(attention)),
                "attention_count": len(attention),
                "attention": attention,
                "passengers": digest["gateline"]["passengers"],  # type: ignore[index]
                "dispatched": digest["dispatch"]["dispatched"],  # type: ignore[index]
                "peak_occupancy_percent": digest["crowd"]["peak_occupancy_percent"],  # type: ignore[index]
            }
        )
    readiness_entries.sort(
        key=lambda entry: (-int(str(entry["attention_count"])), str(entry["station"]))
    )
    bands = {
        band: sum(1 for entry in readiness_entries if entry["band"] == band)
        for band in _BANDS
    }
    return {
        "date": day,
        "stations": readiness_entries,
        "bands": bands,
        "ready": bands["ready"],
        "partial": any(
            entry["band"] in ("strained", "critical") for entry in readiness_entries
        ),
    }


_BANDS = ("ready", "watch", "strained", "critical")
