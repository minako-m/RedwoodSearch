from hypothesis import given, settings
from hypothesis import strategies as st

from core.schedule import BusyTime, Meeting, Section, check
from core.suggest import new_conflicts, suggest

MON, TUE, WED, THU, FRI = 1, 2, 4, 8, 16
TERM = "2026-2027 Autumn"


def section(
    id: str,
    *meetings: Meeting,
    course_id: int = 1,
    component: str = "LEC",
    timing: str = "scheduled",
) -> Section:
    return Section(id, TERM, course_id, f"C{course_id}", component, 3, 5, timing, meetings)  # type: ignore[arg-type]


LECTURE = section("LEC 01", Meeting(MON | WED | FRI, 690, 740))
DISCUSSIONS = [
    section("DIS 02", Meeting(TUE, 480, 530), component="DIS"),  # 8:00 AM, early
    section("DIS 03", Meeting(TUE, 900, 950), component="DIS"),  # 3:00 PM
    section("DIS 04", Meeting(MON, 900, 950), component="DIS"),  # Monday, a day already used
    section("DIS 05", Meeting(THU, 1110, 1160), component="DIS"),  # 6:30 PM, late
]
COURSE = [LECTURE, *DISCUSSIONS]


def test_one_section_of_each_kind() -> None:
    options = suggest(COURSE, plan=[])
    assert options
    for option in options:
        assert sum(s.startswith("LEC") for s in option.sections) == 1
        assert sum(s.startswith("DIS") for s in option.sections) == 1


def test_skips_combinations_that_clash_with_the_plan_or_busy_times() -> None:
    other_class = section("OTHER", Meeting(TUE, 900, 1000), course_id=2)  # clashes with DIS 03
    gym = BusyTime("gym", "Gym", MON, 880, 960)  # clashes with DIS 04
    options = suggest(COURSE, plan=[other_class], busy=[gym], k=10)
    picked = {s for o in options for s in o.sections}
    assert "DIS 03" not in picked and "DIS 04" not in picked
    assert {"DIS 02", "DIS 05"} <= picked


def test_ranks_by_early_late_and_extra_days() -> None:
    options = suggest(COURSE, plan=[], k=10)
    # With an empty plan the lecture adds Mon/Wed/Fri. DIS 04 is on Monday too (3 days on campus);
    # DIS 03 adds Tuesday (4); DIS 05 adds Thursday and is late; DIS 02 adds Tuesday and is early.
    assert [o.sections[0] for o in options] == ["DIS 04", "DIS 03", "DIS 05", "DIS 02"]
    assert [o.new_days for o in options] == [3, 4, 4, 4]
    assert options[-1].early_meetings == 1 and options[-2].late_meetings == 1


def test_ignores_the_course_s_own_sections_already_in_the_plan() -> None:
    # Swapping: the current lecture and discussion mustn't block the alternatives.
    options = suggest(COURSE, plan=[LECTURE, DISCUSSIONS[1]], k=10)
    assert len(options) == 4


def test_overlaps_the_plan_already_had_dont_block_suggestions() -> None:
    # Two other classes clash with each other (Tue 10:00-11:00 vs 10:30-11:30), away from CS times.
    a = section("PSYCH 50", Meeting(TUE, 600, 660), course_id=50)
    b = section("PSYCH 252", Meeting(TUE, 630, 690), course_id=252)
    assert not check([a, b]).valid
    assert len(suggest(COURSE, plan=[a, b], k=10)) == 4  # every CS option still fits


def test_nothing_fits() -> None:
    blocked = BusyTime("all", "Busy", 127, 0, 1440)
    assert suggest(COURSE, plan=[], busy=[blocked]) == []


def test_tba_only_kinds_are_offered_last_and_flagged() -> None:
    tba_lab = section("LAB 01", component="LAB", timing="tba")
    options = suggest([LECTURE, tba_lab], plan=[])
    [option] = options
    assert option.unchecked and option.sections == ("LAB 01", "LEC 01")


def test_by_arrangement_sections_are_left_out() -> None:
    study = section("INS 01", component="INS", timing="arranged")
    assert [o.sections for o in suggest([LECTURE, study], plan=[])] == [("LEC 01",)]


def test_k_limits_results() -> None:
    assert len(suggest(COURSE, plan=[], k=2)) == 2


# --- property: every suggestion really fits ------------------------------------------------------


@st.composite
def courses(draw: st.DrawFn) -> list[Section]:
    out = []
    for kind in draw(
        st.lists(st.sampled_from(["LEC", "DIS", "LAB"]), min_size=1, max_size=3, unique=True)
    ):
        for i in range(draw(st.integers(1, 4))):
            start = draw(st.integers(8 * 60, 20 * 60)) // 10 * 10
            out.append(
                section(
                    f"{kind} {i}",
                    Meeting(draw(st.integers(1, 31)), start, start + 50),
                    component=kind,
                )
            )
    return out


@st.composite
def plans(draw: st.DrawFn) -> list[Section]:
    out = []
    for i in range(draw(st.integers(0, 4))):
        start = draw(st.integers(8 * 60, 20 * 60)) // 10 * 10
        out.append(
            section(
                f"P{i}", Meeting(draw(st.integers(1, 31)), start, start + 80), course_id=100 + i
            )
        )
    return out


@settings(max_examples=200, deadline=None)
@given(courses(), plans())
def test_every_suggestion_is_conflict_free_and_complete(
    course: list[Section], plan: list[Section]
) -> None:
    by_id = {s.id: s for s in course}
    kinds = {s.component for s in course}
    for option in suggest(course, plan, k=50):
        picked = [by_id[i] for i in option.sections]
        assert {s.component for s in picked} == kinds  # one of each kind
        # Really fits: no conflict touches the picked sections (the plan may clash with itself).
        result = check(plan + picked)
        assert not new_conflicts(result.conflicts, set(option.sections))
