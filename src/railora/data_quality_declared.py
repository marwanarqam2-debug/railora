"""Declared families: values outside the form their column declares.

Beside the shape, spelling, form and link families: a suffixed
status recorded as blank or padded away from its vocabulary, a
confidence or risk band spelled as nothing, a structure grade
outside the five steps its register declares, a serial that
names no part. Each column here carries a CHECK vocabulary or
bound in its migration, so a stored value outside it arrived
after the checks were dropped -- declared over the column
shapes the live schema exposes, counting only, in a module
sized under the guard from the start.
"""

from __future__ import annotations

from railora import data_quality_core as core
from railora import values
from railora.store import Store

_family = core._shaped_family


def _is_suffixed_status(column: str) -> bool:
    return column.endswith("_status")


def blank_suffixed_status_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """``*_status`` columns filled in with blank text.

    The blank-status family judges a register's own lifecycle
    ``status``; this judges the sub-lifecycles spelled with a
    prefix -- a complaint's ``compensation_status``, a hazard's
    ``remedial_status`` -- each declared NOT NULL with a CHECK
    vocabulary whose resting value is ``'none'``. A blank one
    is in no vocabulary: the compensation board that splits by
    due, paid and waived loses the row, and the remedial board
    cannot say whether the work is open or done, while both
    registers still count the row as tracked. Error beside
    the blank status itself: the sub-lifecycle cannot be
    stated, and no honest writer stores the blank -- the
    resting state already has a spelling.
    """
    return _family(store, schema, matches=_is_suffixed_status, predicate=core._blank_text)


def padded_suffixed_status_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """``*_status`` columns padded with surrounding whitespace.

    A ``compensation_status`` of ``' due'`` is not blank, so
    it passes the blank family beside this one, yet no board
    filtering on ``due`` will ever list the complaint as
    owed, and a ``remedial_status`` of ``'done '`` leaves the
    hazard off the closed list while the register counts it
    remedied. The vocabularies are CHECKed exact spellings,
    so a padded value could only be stored after the checks
    were dropped. Error for the same reason a padded own
    status is: state-based reports lose the row while totals
    keep counting it.
    """
    return _family(store, schema, matches=_is_suffixed_status, predicate=core._padded_text)


# Declared spellings whose vocabulary has no blank member: a
# forecast's confidence (high, medium, low) and a hazard's
# risk band (low, medium, high, intolerable), each CHECKed in
# its migration with a stated resting value. The age band is
# deliberately absent here -- its vocabulary declares the
# blank itself as "not stated" -- and joins only the padded
# family below, where a padded spelling is in no vocabulary.
DECLARED_SPELLING_COLUMNS = ("confidence", "risk_band")


def _is_declared_spelling(column: str) -> bool:
    return column in DECLARED_SPELLING_COLUMNS


def blank_declared_spelling_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Confidence and risk-band columns filled in with blank text.

    A null confidence would be a stated absence; a blank one
    claims the judgement was recorded and records none of it,
    so the forecast groups apart from every confidence the
    board splits by, and a blank risk band leaves the hazard
    in no band at all while the register counts it assessed.
    Warning beside the blank classification: the row stays
    addressable, only its declared judgement is missing, and
    only the owning register can say whether the blank was a
    redaction rather than corruption.
    """
    return _family(store, schema, matches=_is_declared_spelling, predicate=core._blank_text)


PADDED_SPELLING_COLUMNS = (*DECLARED_SPELLING_COLUMNS, "age_band")


def _is_padded_spelling(column: str) -> bool:
    return column in PADDED_SPELLING_COLUMNS


def padded_declared_spelling_checks(
    store: Store, schema: dict[str, list[str]]
) -> list[values.Report]:
    """Declared spellings padded with surrounding whitespace.

    The blank family beside this one judges a confidence or
    risk band recorded as nothing; this is the subtler
    spelling -- ``' high'`` confidence, ``'intolerable '``
    risk band, ``' adult'`` age band. None is blank, so each
    passes presence, and the age band's declared blank does
    not excuse it: padded, the value is in no CHECK
    vocabulary, so every board filtering on the exact
    spelling silently misses the row while totals count it
    assessed. Error beside the padded classification, whose
    grouping lie this repeats one vocabulary over.
    """
    return _family(store, schema, matches=_is_padded_spelling, predicate=core._padded_text)


def _is_grade(column: str) -> bool:
    return column == "grade"


def _outside_grade(column: str) -> str:
    """Below the first step or above the fifth."""
    return f'"{column}" < 1 OR "{column}" > 5'


def grade_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Structure grades outside the declared 1..5.

    A structure assessment grades condition on five steps,
    CHECKed 1..5 where the register declares it, and every
    renewal board ranks by that grade. A stored 0 reads as
    better than the best step and a 7 as worse than the
    worst, so either quietly reorders the renewal queue
    against honest assessments. The ``condition_grade``
    spelling stays out -- it is a word vocabulary judged by
    the enum-spelling families, and a numeric predicate over
    words would flag every honest one. Warning beside the
    risk ratings: the assessment is readable, only its place
    in the order cannot be stated.
    """
    return _family(store, schema, matches=_is_grade, predicate=_outside_grade)


def _is_serial(column: str) -> bool:
    return column == "serial"


def blank_serial_checks(store: Store, schema: dict[str, list[str]]) -> list[values.Report]:
    """Serial columns filled in with blank text.

    A fitted part's serial is declared NOT NULL with no
    resting spelling: it is how the part is identified when
    a recall, a warranty claim or a failure investigation
    names the batch it came from. A blank serial claims the
    identification was recorded and records none of it, so
    the part groups with every other blank-serial part and
    no investigation can tell them apart. Warning rather
    than error: the fitment itself is coherent and
    addressable by its register reference, only the part's
    identity is missing, and only the depot that fitted it
    can say whether the plate was unreadable.
    """
    return _family(store, schema, matches=_is_serial, predicate=core._blank_text)


# (family name, severity, runner) for the declared families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
DECLARED_FAMILIES = (
    ("blank_suffixed_status", "error", blank_suffixed_status_checks),
    ("padded_suffixed_status", "error", padded_suffixed_status_checks),
    ("blank_declared_spelling", "warning", blank_declared_spelling_checks),
    ("padded_declared_spelling", "error", padded_declared_spelling_checks),
    ("grade_out_of_range", "warning", grade_checks),
    ("blank_serial", "warning", blank_serial_checks),
)
