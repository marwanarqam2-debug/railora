"""Adhesion treatment runs: sanding and railhead trains over a section.

Leaf-fall and ice make rails slippery; the answer is a treatment
train -- a powered unit and a qualified driver running the section
laying sand or cleaning the railhead -- planned against the reading
that called for it, authorised by a second person, and completed
with the material actually used. A run is refused while its unit or
driver is already committed (another treatment, a formed service, a
rostered duty), while an approved possession closes the section, or
while a weather closure says the section is unsafe at any speed: a
treatment train is still a train.

Completed treatment decays: adhesion state judges a section from
its latest leaf-fall or ice reading, reduced by a treatment
completed in the previous twelve hours, so control can see which
high-risk sections are treated and which are merely hoped for.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from railora import crew, network, records, stock, timetable, values, weather
from railora import weather_restrictions as restrictions
from railora.errors import ConflictError, StateError, ValidationError, require_second_person
from railora.store import Store, utc_now_iso

TREATMENT_KINDS = ("sanding", "railhead_treatment", "de_icing", "snow_clearing", "leaf_clearing")
TREATMENT_STATUSES = ("planned", "authorised", "completed", "cancelled")
# kind -> phenomena it answers, and the adhesion-risk reduction a
# completed run earns for the following twelve hours.
_KIND_ANSWERS: dict[str, tuple[tuple[str, ...], int]] = {
    "sanding": (("leaf_fall", "ice"), 30),
    "railhead_treatment": (("leaf_fall", "ice"), 40),
    "leaf_clearing": (("leaf_fall",), 35),
    "de_icing": (("ice", "snow"), 30),
    "snow_clearing": (("snow",), 20),
}
_SAND_KINDS = ("sanding", "railhead_treatment")
_POWERED = ("locomotive", "dmu", "emu")
_TREATMENT_EFFECT_MIN = 12 * 60


@dataclass(frozen=True)
class TreatmentRun(records.ReferencedRecord):
    id: int
    reference: str
    kind: str
    section_id: int
    section: str
    reading_id: int | None
    reading_reference: str | None
    run_on: str
    start_min: int
    end_min: int
    unit_code: str
    driver_code: str
    status: str
    planned_by: str
    authorised_by: str | None
    completed_by: str | None
    completed_end_min: int | None
    sand_kg: int
    note: str

    presentation_drop_extra = ("section_id", "reading_id", "start_min", "end_min")

    @property
    def starts_at(self) -> int:
        return weather.moment(self.run_on, self.start_min)

    @property
    def ends_at(self) -> int:
        end = self.completed_end_min if self.status == "completed" else self.end_min
        return weather.moment(self.run_on, end or self.end_min)

    def presentation_extra(self) -> values.Report:
        return {"window": values.clock_window(self.start_min, self.end_min)}


_RUN_SELECT = (
    "SELECT t.*, s.from_code || '-' || s.to_code AS section, "
    "w.reference AS reading_reference FROM treatment_runs t "
    "JOIN sections s ON s.id = t.section_id "
    "LEFT JOIN weather_readings w ON w.id = t.reading_id "
)
_run_from_row = records.row_factory(TreatmentRun)
get_run = records.reference_getter(
    _RUN_SELECT + "WHERE t.reference = ?", _run_from_row, "treatment run"
)


def _service_clashes(
    store: Store, unit_code: str, driver_code: str, window: tuple[int, int], day: date
) -> list[str]:
    """Formed services and rostered duties the unit or driver already works."""
    nearby = [(day + timedelta(days=offset)).isoformat() for offset in (-1, 0, 1)]
    treatment_rows = store.fetchall(
        "SELECT DISTINCT s.id AS id FROM services s "
        "LEFT JOIN formations f ON f.service_id = s.id "
        "LEFT JOIN stock_units u ON u.id = f.unit_id "
        "LEFT JOIN roster r ON r.service_id = s.id "
        "LEFT JOIN crew_members c ON c.id = r.crew_id "
        "WHERE s.status <> 'cancelled' AND s.service_date IN (?, ?, ?) "
        "AND (u.code = ? OR c.code = ?)",
        (*nearby, unit_code, driver_code),
    )
    clashes = []
    for treatment_service in timetable.services_by_ids(
        store, [int(treatment_row["id"]) for treatment_row in treatment_rows]
    ):
        service_window = stock.service_window(treatment_service)
        if service_window and weather.windows_overlap(service_window, window):
            clashes.append(f"service {treatment_service.code} on {treatment_service.service_date}")
    return clashes


def _require_clear(
    store: Store,
    *,
    section: network.Section,
    unit_code: str,
    driver_code: str,
    day: date,
    window: tuple[int, int],
    exclude_id: int = -1,
) -> None:
    """Unit, driver, possession and closure all clear for the window."""
    for other in list_runs(store):
        if other.id == exclude_id or other.status not in ("planned", "authorised"):
            continue
        if not weather.windows_overlap((other.starts_at, other.ends_at), window):
            continue
        if other.unit_code == unit_code:
            raise ConflictError(
                f"unit {unit_code} already works treatment {other.reference} then",
                code="treatment_unit_busy",
            )
        if other.driver_code == driver_code:
            raise ConflictError(
                f"driver {driver_code} already works treatment {other.reference} then",
                code="treatment_driver_busy",
            )
    clashes = _service_clashes(store, unit_code, driver_code, window, day)
    if clashes:
        raise ConflictError(
            f"the unit or driver is committed to {clashes[0]} then", code="treatment_committed"
        )
    for treatment_row in store.fetchall(
        "SELECT id, possession_date, start_min, end_min FROM possessions "
        "WHERE section_id = ? AND status IN ('approved', 'active')",
        (section.id,),
    ):
        possession_window = (
            weather.moment(str(treatment_row["possession_date"]), int(treatment_row["start_min"])),
            weather.moment(str(treatment_row["possession_date"]), int(treatment_row["end_min"])),
        )
        if weather.windows_overlap(possession_window, window):
            raise ConflictError(
                f"possession {treatment_row['id']} closes "
                f"{section.from_code}-{section.to_code} then; "
                "a treatment train cannot run into it",
                code="treatment_possession",
            )
    for closure in restrictions.list_restrictions(
        store,
        status="active",
        kind="closure",
        section_from=section.from_code,
        section_to=section.to_code,
    ):
        if weather.windows_overlap((closure.starts_at, closure.ends_at), window):
            raise ConflictError(
                f"weather closure {closure.reference} closes the section then; "
                "inspect and lift it before running treatment",
                code="treatment_closed",
            )


def plan_run(
    store: Store,
    actor: str | None,
    from_code: str,
    to_code: str,
    *,
    kind: str,
    run_on: str,
    start_min: int,
    end_min: int,
    unit_code: str,
    driver_code: str,
    reading_reference: values.MaybeStr = None,
    note: str = "",
) -> TreatmentRun:
    """Plan one treatment run, crewed, powered and clear of commitments."""
    run_kind = values.require_choice(kind, TREATMENT_KINDS, field="treatment kind")
    day = values.parse_date(run_on, field="run_on")
    run_start = values.int_range(start_min, "start_min", 0, 1439)
    run_end = values.int_range(end_min, "end_min", 1, 2879)
    if not 15 <= run_end - run_start <= 720:
        raise ValidationError(
            "a treatment run lasts 15 minutes to 12 hours", code="treatment_window"
        )
    plan_remark = values.note_text(note)
    with store.mutation(actor) as who:
        treatment_section = network.require_section(store, from_code, to_code)
        treatment_unit = stock.get_unit(store, unit_code)
        if treatment_unit.kind not in _POWERED or treatment_unit.status != "available":
            raise StateError(
                f"unit {treatment_unit.code} is a {treatment_unit.kind} "
                f"in {treatment_unit.status} state; "
                "treatment needs an available powered unit",
                code="treatment_unit",
            )
        driver = crew.get_member(store, driver_code)
        if driver.role != "driver":
            raise ValidationError(
                f"{driver.code} is a {driver.role}, not a driver", code="treatment_driver"
            )
        unqualified = [
            end_code
            for end_code in (treatment_section.from_code, treatment_section.to_code)
            if end_code not in driver.qualifications
        ]
        if unqualified:
            raise ConflictError(
                f"driver {driver.code} is not qualified for {', '.join(unqualified)}",
                code="treatment_driver",
            )
        treatment_reading: weather.WeatherReading | None = None
        if reading_reference:
            treatment_reading = weather.active_reading(store, reading_reference, "treated under")
            answers = _KIND_ANSWERS[run_kind][0]
            if treatment_reading.phenomenon not in answers:
                raise ValidationError(
                    f"{run_kind} answers {'/'.join(answers)}, not {treatment_reading.phenomenon}",
                    code="treatment_phenomenon",
                )
            acted = weather.section_for_reading(
                store, treatment_reading, treatment_section.from_code, treatment_section.to_code
            )
            if acted.id != treatment_section.id:
                raise ConflictError(
                    f"reading {treatment_reading.reference} acts on another section",
                    code="treatment_section",
                )
            reading_window = (
                weather.moment(treatment_reading.valid_on, treatment_reading.start_min),
                weather.moment(treatment_reading.valid_on, treatment_reading.end_min),
            )
            if not weather.windows_overlap(
                reading_window,
                (
                    weather.moment(day.isoformat(), run_start),
                    weather.moment(day.isoformat(), run_end),
                ),
            ):
                raise ValidationError(
                    "the run does not overlap the reading that called for it",
                    code="treatment_window",
                )
        _require_clear(
            store,
            section=treatment_section,
            unit_code=treatment_unit.code,
            driver_code=driver.code,
            day=day,
            window=(
                weather.moment(day.isoformat(), run_start),
                weather.moment(day.isoformat(), run_end),
            ),
        )
        reference = records.new_reference(store, "treatment_runs", "TR")
        store.execute(
            "INSERT INTO treatment_runs(reference, kind, section_id, reading_id, run_on, "
            "start_min, end_min, unit_code, driver_code, status, planned_by, note, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?, ?)",
            (
                reference,
                run_kind,
                treatment_section.id,
                treatment_reading.id if treatment_reading else None,
                day.isoformat(),
                run_start,
                run_end,
                treatment_unit.code,
                driver.code,
                who,
                plan_remark,
                utc_now_iso(),
            ),
        )
        store.audit(who, "weather.treatment_plan", "treatment_run", reference, run_kind)
    return get_run(store, reference)


def transition_run(
    store: Store,
    actor: str | None,
    run_reference: str,
    wanted_status: str,
    *,
    completed_end_min: int | None = None,
    sand_kg: int = 0,
    note: str = "",
) -> TreatmentRun:
    """Authorise, complete or cancel a run, each from its proper state.

    Authorisation is a second person's act and re-checks every
    commitment, because a unit can be diagrammed away between
    planning and authorising. Completion records when the run
    actually finished and, for sanding kinds, the sand it laid.
    """
    wanted = values.require_choice(
        wanted_status, ("authorised", "completed", "cancelled"), field="status"
    )
    transition_remark = values.note_text(note)
    with store.mutation(actor) as who:
        treatment_run = get_run(store, run_reference)
        allowed = {
            "authorised": ("planned",),
            "completed": ("authorised",),
            "cancelled": ("planned", "authorised"),
        }[wanted]
        if treatment_run.status not in allowed:
            raise StateError(
                f"treatment run {treatment_run.reference} is {treatment_run.status} "
                f"and cannot become {wanted}",
                code="treatment_state",
            )
        if wanted == "authorised":
            require_second_person(
                who, treatment_run.planned_by, "authorising needs a second person"
            )
            treatment_section = network.get_section(store, treatment_run.section_id)
            _require_clear(
                store,
                section=treatment_section,
                unit_code=treatment_run.unit_code,
                driver_code=treatment_run.driver_code,
                day=date.fromisoformat(treatment_run.run_on),
                window=(treatment_run.starts_at, treatment_run.ends_at),
                exclude_id=treatment_run.id,
            )
            store.execute(
                "UPDATE treatment_runs SET status = 'authorised', authorised_by = ? WHERE id = ?",
                (who, treatment_run.id),
            )
        elif wanted == "completed":
            if completed_end_min is None:
                raise ValidationError(
                    "completing a run states when it finished (--end)", code="treatment_window"
                )
            finished = values.int_range(completed_end_min, "completed_end_min", 1, 2879)
            if not treatment_run.start_min < finished <= treatment_run.start_min + 720:
                raise ValidationError(
                    "a run finishes after it starts, within 12 hours", code="treatment_window"
                )
            laid = values.int_range(sand_kg, "sand_kg", 0, 100000)
            if treatment_run.kind in _SAND_KINDS and laid == 0:
                raise ValidationError(
                    f"a {treatment_run.kind} run records the sand it laid (--sand-kg)",
                    code="treatment_material",
                )
            if treatment_run.kind not in _SAND_KINDS and laid:
                raise ValidationError(
                    f"a {treatment_run.kind} run lays no sand; record material in the note",
                    code="treatment_material",
                )
            store.execute(
                "UPDATE treatment_runs SET status = 'completed', completed_by = ?, "
                "completed_end_min = ?, sand_kg = ?, note = ? WHERE id = ?",
                (who, finished, laid, transition_remark or treatment_run.note, treatment_run.id),
            )
        else:
            store.execute(
                "UPDATE treatment_runs SET status = 'cancelled', note = ? WHERE id = ?",
                (transition_remark or treatment_run.note, treatment_run.id),
            )
        store.audit(
            who,
            f"weather.treatment_{wanted}",
            "treatment_run",
            treatment_run.reference,
            transition_remark,
        )
    return get_run(store, run_reference)


def list_runs(
    store: Store,
    *,
    status: values.MaybeStr = None,
    kind: values.MaybeStr = None,
    on_date: values.MaybeStr = None,
    unit_code: values.MaybeStr = None,
    driver_code: values.MaybeStr = None,
    section_from: values.MaybeStr = None,
    section_to: values.MaybeStr = None,
) -> list[TreatmentRun]:
    """Treatment runs in running order, optionally filtered."""
    run_section_id = network.section_filter_id(store, section_from, section_to)
    run_filters = (
        values.choice_or_none(status, TREATMENT_STATUSES, field="status"),
        values.choice_or_none(kind, TREATMENT_KINDS, field="treatment kind"),
        values.date_or_none(on_date, field="on"),
        values.code_or_none(unit_code, field="unit code"),
        values.code_or_none(driver_code, field="driver code"),
        run_section_id,
    )
    return records.filtered_list(
        store,
        _RUN_SELECT,
        ("t.status", "t.kind", "t.run_on", "t.unit_code", "t.driver_code", "t.section_id"),
        run_filters,
        "t.run_on, t.start_min, t.reference",
        _run_from_row,
    )


def adhesion_state(
    store: Store, section_from: str, section_to: str, *, on_date: str, at_min: int = 0
) -> values.Report:
    """A state_section's adhesion risk now: latest reading less recent treatment."""
    state_day = values.judged_day(on_date)
    minute = values.int_range(at_min, "at_min", 0, 1439)
    state_section = network.require_section(store, section_from, section_to)
    judged_at = weather.moment(state_day, minute)
    treatment_candidates = [
        treatment_reading
        for treatment_reading in weather.list_readings(store, status="active")
        if treatment_reading.phenomenon in ("leaf_fall", "ice")
        and treatment_reading.adhesion_risk is not None
        and (
            treatment_reading.section_id == state_section.id
            or treatment_reading.station_code in (state_section.from_code, state_section.to_code)
        )
        and weather.moment(treatment_reading.valid_on, treatment_reading.start_min) <= judged_at
        and judged_at < weather.moment(treatment_reading.valid_on, treatment_reading.end_min) + 1440
    ]
    treatment_latest = max(
        treatment_candidates,
        key=lambda reading: weather.moment(reading.valid_on, reading.start_min),
        default=None,
    )
    base = (
        treatment_latest.adhesion_risk
        if treatment_latest and treatment_latest.adhesion_risk is not None
        else None
    )
    recent = [
        treatment_run
        for treatment_run in list_runs(
            store,
            status="completed",
            section_from=state_section.from_code,
            section_to=state_section.to_code,
        )
        if treatment_run.ends_at <= judged_at < treatment_run.ends_at + _TREATMENT_EFFECT_MIN
    ]
    treatment = max(recent, key=lambda run: run.ends_at, default=None)
    reduction = _KIND_ANSWERS[treatment.kind][1] if treatment else 0
    residual = max(0, base - reduction) if base is not None else None
    return {
        "section": f"{state_section.from_code}-{state_section.to_code}",
        "on_date": state_day,
        "at": values.format_clock(minute),
        "reading": treatment_latest.reference if treatment_latest else None,
        "phenomenon": treatment_latest.phenomenon if treatment_latest else None,
        "base_risk": base,
        "treatment": treatment.reference if treatment else None,
        "treatment_kind": treatment.kind if treatment else None,
        "reduction": reduction if base is not None else 0,
        "residual_risk": residual,
        "treated": treatment is not None,
        "partial": residual is not None and residual >= 70,
    }
