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


# (family name, severity, runner) for the declared families, in
# catalogue order, extended into SHAPE_FAMILIES by
# railora.data_quality_shapes beside the shape runners.
DECLARED_FAMILIES = (("blank_suffixed_status", "error", blank_suffixed_status_checks),)
