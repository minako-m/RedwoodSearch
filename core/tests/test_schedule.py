import random
from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from core.schedule import BusyTime, Meeting, Section, check, dates_overlap

MON, TUE, WED, THU, FRI = 1, 2, 4, 8, 16
TERM = "2026-2027 Autumn"


def section(
    id: str,
    *meetings: Meeting,
    course: str | None = None,
    course_id: int | None = None,
    component: str = "LEC",
    units: tuple[int, int] = (3, 3),
    timing: str = "scheduled",
) -> Section:
    return Section(
        id=id,
        term=TERM,
        course_id=course_id if course_id is not None else hash(course or id) % 10**6,
        course=course or id,
        component=component,
        units_min=units[0],
        units_max=units[1],
        timing=timing,  # type: ignore[arg-type]
        meetings=meetings,
    )


# --- examples ----------------------------------------------------------------------------------


def test_overlapping_lectures_conflict() -> None:
    # AA 103 and AA 116, both Tue/Thu around 12-1:20 PM.
    a = section("AA 103", Meeting(TUE | THU, 720, 800))
    b = section("AA 116", Meeting(TUE | THU, 730, 810))
    result = check([a, b])
    assert not result.valid
    [conflict] = result.conflicts
    assert (conflict.section, conflict.other, conflict.other_is_busy) == ("AA 103", "AA 116", False)
    assert (conflict.days, conflict.start, conflict.end) == (TUE | THU, 730, 800)


def test_different_days_and_back_to_back_do_not_conflict() -> None:
    a = section("A", Meeting(MON | WED, 600, 650))
    b = section("B", Meeting(TUE | THU, 600, 650))
    c = section("C", Meeting(MON, 650, 700))  # starts when A ends
    assert check([a, b, c]).valid


def test_partial_quarter_classes_in_the_same_slot_do_not_conflict() -> None:
    early = Meeting(TUE, 900, 1000, date(2026, 9, 21), date(2026, 10, 23))
    late = Meeting(TUE, 900, 1000, date(2026, 10, 26), date(2026, 12, 4))
    whole_quarter = Meeting(TUE, 930, 1030)  # no dates
    assert check([section("Early", early), section("Late", late)]).valid
    assert not check([section("Early", early), section("Whole", whole_quarter)]).valid


def test_busy_time_conflicts_regardless_of_dates() -> None:
    gym = BusyTime("busy-1", "Gym", MON | WED, 17 * 60, 18 * 60)
    evening = section(
        "X", Meeting(WED, 17 * 60 + 30, 19 * 60, date(2026, 11, 1), date(2026, 11, 15))
    )
    result = check([evening], [gym])
    [conflict] = result.conflicts
    assert (conflict.other, conflict.other_is_busy, conflict.days) == ("busy-1", True, WED)


def test_arranged_and_tba_never_conflict_and_tba_is_unchecked() -> None:
    lecture = section("LEC", Meeting(MON, 600, 700))
    study = section("INS", Meeting(MON, 600, 700), component="INS", timing="arranged")
    tba = section("TBA", timing="tba")
    result = check([lecture, study, tba], [BusyTime("b", "Gym", MON, 600, 700)])
    assert {c.section for c in result.conflicts} == {"LEC"}
    assert result.unchecked == ("TBA",)


def test_units_count_once_per_course() -> None:
    lecture = section(
        "106B-LEC", Meeting(MON, 600, 650), course="CS 106B", course_id=1, units=(3, 5)
    )
    discussion = section(
        "106B-DIS",
        Meeting(TUE, 600, 650),
        course="CS 106B",
        course_id=1,
        component="DIS",
        units=(3, 5),
    )
    psych = section("PSYCH 1", Meeting(WED, 600, 650), units=(5, 5))
    result = check([lecture, discussion, psych])
    assert (result.units_min, result.units_max) == (8, 10)


def test_same_course_twice_is_a_warning_not_a_conflict() -> None:
    cs = section("CS 152", Meeting(MON, 600, 650), course="CS 152", course_id=7)
    comm = section("COMM 122", Meeting(TUE, 600, 650), course="COMM 122", course_id=7)
    result = check([cs, comm])
    assert result.valid
    assert [(w.kind, w.sections) for w in result.warnings] == [
        ("same_course", ("COMM 122", "CS 152"))
    ]
    assert (result.units_min, result.units_max) == (3, 3)  # one course, counted once


def test_two_sections_of_the_same_kind_is_a_warning() -> None:
    dis2 = section("DIS 02", Meeting(MON, 600, 650), course="CS 106B", course_id=1, component="DIS")
    dis5 = section("DIS 05", Meeting(TUE, 600, 650), course="CS 106B", course_id=1, component="DIS")
    [warning] = check([dis2, dis5]).warnings
    assert (warning.kind, warning.sections) == ("same_component", ("DIS 02", "DIS 05"))


def test_duplicate_section_is_ignored() -> None:
    a = section("A", Meeting(MON, 600, 650))
    assert check([a, a]).valid


def test_mixed_terms_are_rejected() -> None:
    autumn = section("A", Meeting(MON, 600, 650))
    winter = Section("B", "2026-2027 Winter", 2, "B", "LEC", 3, 3, "scheduled", ())
    with pytest.raises(ValueError, match="different terms"):
        check([autumn, winter])


def test_dates_overlap_is_inclusive() -> None:
    a = Meeting(MON, 0, 1, date(2026, 9, 21), date(2026, 10, 1))
    b = Meeting(MON, 0, 1, date(2026, 10, 1), date(2026, 10, 9))
    assert dates_overlap(a, b)


# --- properties --------------------------------------------------------------------------------

QUARTER_START = date(2026, 9, 21)


@st.composite
def meetings(draw: st.DrawFn) -> Meeting:
    start = draw(st.integers(7 * 60, 21 * 60)) // 10 * 10  # 10-minute grid makes touching common
    length = draw(st.sampled_from([50, 60, 80, 110, 170]))
    dated = draw(st.booleans())
    first = QUARTER_START + timedelta(days=draw(st.integers(0, 60)))
    last = first + timedelta(days=draw(st.integers(0, 40)))
    return Meeting(
        days=draw(st.integers(1, 127)),
        start=start,
        end=start + length,
        start_date=first if dated else None,
        end_date=last if dated else None,
    )


@st.composite
def schedules(draw: st.DrawFn) -> list[Section]:
    count = draw(st.integers(0, 6))
    result = []
    for i in range(count):
        timing = draw(st.sampled_from(["scheduled", "scheduled", "scheduled", "arranged", "tba"]))
        ms = tuple(draw(st.lists(meetings(), min_size=1, max_size=2))) if timing != "tba" else ()
        course_id = draw(st.integers(0, 3))
        result.append(
            section(
                f"S{i}",
                *ms,
                course=f"C{course_id}",
                course_id=course_id,
                component=draw(st.sampled_from(["LEC", "DIS"])),
                units=draw(st.sampled_from([(3, 3), (3, 5), (1, 2), (0, 0)])),
                timing=timing,
            )
        )
    return result


busy_times = st.lists(
    st.builds(
        BusyTime,
        id=st.uuids().map(str),
        label=st.just("Gym"),
        days=st.integers(1, 127),
        start=st.integers(6 * 60, 22 * 60),
        end=st.just(0),
    ).map(lambda b: BusyTime(b.id, b.label, b.days, b.start, b.start + 60)),
    max_size=2,
)


def _brute_force_pairs(sections: list[Section], busy: list[BusyTime]) -> set[tuple[str, str]]:
    """The obviously-correct (slow) answer: compare every minute of every day and date."""

    def minutes(days: int, start: int, end: int) -> set[tuple[int, int]]:
        return {(day, m) for day in range(7) if days >> day & 1 for m in range(start, end)}

    def dates(m: Meeting) -> set[date]:
        if m.start_date is None or m.end_date is None:
            return {QUARTER_START + timedelta(days=i) for i in range(120)}
        return {
            m.start_date + timedelta(days=i) for i in range((m.end_date - m.start_date).days + 1)
        }

    timed = [s for s in sections if s.timing == "scheduled"]
    pairs = set()
    for i, a in enumerate(timed):
        for b in timed[i + 1 :]:
            for ma in a.meetings:
                for mb in b.meetings:
                    same_time = minutes(ma.days, ma.start, ma.end) & minutes(
                        mb.days, mb.start, mb.end
                    )
                    if same_time and dates(ma) & dates(mb):
                        pairs.add(tuple(sorted((a.id, b.id))))
        for m in a.meetings:
            for block in busy:
                if minutes(m.days, m.start, m.end) & minutes(block.days, block.start, block.end):
                    pairs.add((a.id, block.id))
    return pairs  # type: ignore[return-value]


@settings(max_examples=300, deadline=None)
@given(schedules(), busy_times)
def test_matches_brute_force(sections: list[Section], busy: list[BusyTime]) -> None:
    result = check(sections, busy)
    found = {(c.section, c.other) for c in result.conflicts}
    assert found == _brute_force_pairs(sections, busy)
    assert result.valid == (not found)


@given(schedules(), busy_times, st.randoms())
def test_order_does_not_matter(
    sections: list[Section], busy: list[BusyTime], rnd: random.Random
) -> None:
    shuffled, shuffled_busy = sections[:], busy[:]
    rnd.shuffle(shuffled)
    rnd.shuffle(shuffled_busy)
    assert check(shuffled, shuffled_busy) == check(sections, busy)


@given(schedules(), meetings())
def test_adding_a_section_never_removes_conflicts(sections: list[Section], extra: Meeting) -> None:
    before = set(check(sections).conflicts)
    after = set(check([*sections, section("NEW", extra)]).conflicts)
    assert before <= after


@given(schedules())
def test_untimed_sections_never_conflict(sections: list[Section]) -> None:
    untimed = {s.id for s in sections if s.timing != "scheduled"}
    for conflict in check(sections).conflicts:
        assert conflict.section not in untimed and conflict.other not in untimed


@given(schedules())
def test_units_are_per_course_and_in_range(sections: list[Section]) -> None:
    result = check(sections)
    courses = {s.course_id for s in sections}
    assert 0 <= result.units_min <= result.units_max <= 5 * len(courses)
    # Adding another section of a course already in the plan never changes the total.
    if sections:
        twin = sections[0]
        extra = section(
            "TWIN",
            course=twin.course,
            course_id=twin.course_id,
            units=(twin.units_min, twin.units_max),
        )
        again = check([*sections, extra])
        assert (again.units_min, again.units_max) == (result.units_min, result.units_max)
