"""Report-envelope decorators, split from :mod:`railora.values`.

Range and dated reports all open by validating the same span or
as-of day and close by restating it as an envelope. The decorators
here state that once; the wrapped builder declares its bound
parameters by the documented naming convention and a rename fails
at decoration time, not at call time. Re-exported from
:mod:`railora.values` so call sites keep one import surface.
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import cast, overload

from railora import values


def _parameters(build: Callable[..., values.Report]) -> list[inspect.Parameter]:
    """A builder's declared parameters, in order, for bound lookup."""
    return list(inspect.signature(build).parameters.values())


def range_report(build: Callable[..., values.Report]) -> Callable[..., values.Report]:
    """A report over a year-capped range, envelope stated once.

    Range boards all opened by validating the same from/to span
    and closed by restating it as the ``from``/``to`` envelope.
    The wrapped builder's bound parameters -- the adjacent pair
    named ``first``/``last``, ``start``/``end`` or ``*_start`` /
    ``*_end`` -- receive the validated bounds as ``date``
    objects or ISO text, as it declares them, and it returns
    its fields; this adds the envelope. Callers still pass
    ``from_date``/``to_date`` in the bounds' place.
    """
    parameters = _parameters(build)
    starts = [
        index
        for index, param in enumerate(parameters)
        if param.name in ("first", "start", "start_day")
        or param.name.endswith("_start")
    ]
    # Fail at decoration time, not at call time: a renamed bound
    # parameter must break import loudly rather than silently
    # rebind the range onto the wrong argument.
    if len(starts) != 1 or starts[0] + 1 >= len(parameters):
        raise TypeError(
            f"range_report builder {build.__qualname__} must declare exactly one "
            "adjacent first/last, start/end or *_start/*_end parameter pair"
        )
    bound_index = starts[0]
    first_name, last_name = (
        parameters[bound_index].name,
        parameters[bound_index + 1].name,
    )
    if last_name not in ("last", "end", "end_day") and not last_name.endswith("_end"):
        raise TypeError(
            f"range_report builder {build.__qualname__} bound pair "
            f"{first_name}/{last_name} is not a recognised range pair"
        )
    if str(parameters[bound_index].annotation) not in ("date", "str"):
        raise TypeError(
            f"range_report builder {build.__qualname__} bound parameter "
            f"{first_name} must be annotated date or str"
        )
    as_dates = "date" in str(parameters[bound_index].annotation)

    @functools.wraps(build)
    def ranged(*args: object, **kwargs: object) -> values.Report:
        if len(args) > bound_index + 1:
            raw = (str(args[bound_index]), str(args[bound_index + 1]))
            rest = args[bound_index + 2 :]
        else:
            raw = (str(kwargs.pop("from_date")), str(kwargs.pop("to_date")))
            rest = ()
        start_day, end_day = values.year_range(*raw)
        bounds: tuple[object, object] = (
            (start_day, end_day)
            if as_dates
            else (start_day.isoformat(), end_day.isoformat())
        )
        if rest or len(args) > bound_index + 1:
            fields = build(*args[:bound_index], *bounds, *rest, **kwargs)
        else:
            fields = build(
                *args, **{first_name: bounds[0], last_name: bounds[1]}, **kwargs
            )
        return {"from": start_day.isoformat(), "to": end_day.isoformat(), **fields}

    return ranged


@overload
def dated_report(
    build: Callable[..., values.Report],
) -> Callable[..., values.Report]: ...


@overload
def dated_report(
    build: None = None, *, key: str = "on_date"
) -> Callable[[Callable[..., values.Report]], Callable[..., values.Report]]: ...


def dated_report(
    build: Callable[..., values.Report] | None = None, *, key: str = "on_date"
) -> (
    Callable[..., values.Report]
    | Callable[[Callable[..., values.Report]], Callable[..., values.Report]]
):
    """A report judged on one as-of day, envelope stated once.

    The builder's day parameter (``day``, ``_day`` or ``*_day``,
    annotated ``date`` or ``str``) receives the parsed day and it
    returns its fields; this adds the envelope under ``key``.
    Callers still pass ``on_date`` exactly as before. A builder
    without exactly one such parameter fails at decoration, so a
    rename breaks import instead of silently rebinding the day.
    """
    if build is None:
        return cast(
            "Callable[[Callable[..., values.Report]], Callable[..., values.Report]]",
            lambda builder: dated_report(builder, key=key),
        )
    parameters = _parameters(build)
    candidates = [
        p for p in parameters if "date" in str(p.annotation) or p.name.endswith("day")
    ]
    if len(candidates) != 1 or str(candidates[0].annotation) not in ("date", "str"):
        raise TypeError(
            f"dated_report builder {build.__qualname__} must declare exactly one "
            "day parameter annotated date or str"
        )
    day_param = candidates[0]
    day_name = day_param.name
    day_index = parameters.index(day_param)
    as_text = str(day_param.annotation) == "str"

    @functools.wraps(build)
    def dated(*args: object, **kwargs: object) -> values.Report:
        if len(args) > day_index:
            day = values.on_day(str(args[day_index]))
            passed: object = day.isoformat() if as_text else day
            args = (*args[:day_index], passed, *args[day_index + 1 :])
            return {key: day.isoformat(), **build(*args, **kwargs)}
        day = values.on_day(str(kwargs.pop("on_date")))
        passed = day.isoformat() if as_text else day
        return {key: day.isoformat(), **build(*args, **{day_name: passed}, **kwargs)}

    return dated
