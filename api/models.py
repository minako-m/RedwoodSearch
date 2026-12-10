"""Response shapes. web/src/api.ts mirrors these; keep the two in sync."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

PrereqStatus = Literal["none", "recommended", "consent", "required"]
Timing = Literal["scheduled", "arranged", "tba"]


class CourseSummary(BaseModel):
    """One row of the course list."""

    subject: str
    code: str
    title: str
    units_min: int
    units_max: int
    gers: list[str]
    terms: list[str]  # quarters with at least one section, in academic-year order
    career: str | None
    also_listed_as: list[str] = []  # other names for the same course, e.g. ["CSRE 372"]


class Prereq(BaseModel):
    status: PrereqStatus
    text: str | None  # the description sentence the status came from
    courses: list[str]


class InstructorOut(BaseModel):
    sunet: str
    name: str
    role: str | None


class MeetingOut(BaseModel):
    days: list[str]  # ["Tue", "Thu"]
    start_minute: int | None  # minutes since midnight
    end_minute: int | None
    start_date: str | None  # ISO date, e.g. "2026-09-21"
    end_date: str | None
    location: str | None
    instructors: list[InstructorOut]


class SectionOut(BaseModel):
    class_id: int
    section_number: str
    component: str
    units_min: int
    units_max: int
    timing: Timing
    instruction_mode: str | None
    enroll_status: str | None
    num_enrolled: int | None
    max_enrolled: int | None
    num_waitlist: int | None
    max_waitlist: int | None
    notes: str | None
    meetings: list[MeetingOut]


class TermSections(BaseModel):
    term: str  # "2026-2027 Autumn"
    quarter: str
    sections: list[SectionOut]


class CourseDetail(BaseModel):
    subject: str
    code: str
    title: str
    description: str
    units_min: int
    units_max: int
    gers: list[str]
    grading: str | None
    career: str | None
    final_exam: str | None
    remote: bool | None
    repeatable: bool | None
    prereq: Prereq
    cross_listings: list[str]  # other names for the same course, e.g. ["COMM 122"]
    terms: list[TermSections]


# --- search --------------------------------------------------------------------------------------

DayName = Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
Quarter = Literal["Autumn", "Winter", "Spring", "Summer"]
Career = Literal["UG", "GR", "MED", "LAW", "GSB"]


class SearchFilters(BaseModel):
    """Structured course search. The Browse page fills this in from its controls; the AI assistant
    will fill in the same shape from a plain-English question. Every field is optional."""

    query: str | None = Field(
        default=None,
        max_length=200,
        description='Keywords or a course code, e.g. "cognition" or "CS 106B".',
    )
    subjects: list[str] = Field(
        default=[], max_length=20, description='Department codes, e.g. ["PSYCH"].'
    )
    quarters: list[Quarter] = Field(
        default=[], description="Offered in at least one of these quarters."
    )
    units_min: int | None = Field(
        default=None, ge=0, le=20, description="Can be taken for at least this many units."
    )
    units_max: int | None = Field(
        default=None, ge=0, le=20, description="Can be taken for at most this many units."
    )
    gers: list[str] = Field(
        default=[],
        max_length=10,
        description='Satisfies at least one of these requirements, e.g. ["WAY-SI"].',
    )
    no_prerequisites: bool = Field(
        default=False,
        description="No hard prerequisites (courses with only recommended preparation count).",
    )
    max_course_number: int | None = Field(
        default=None, ge=0, le=999, description="Course number at most this, e.g. 99 for intro."
    )
    min_course_number: int | None = Field(
        default=None, ge=0, le=999, description="Course number at least this, e.g. 100 for 100+."
    )
    careers: list[Career] = Field(default=[], description='Course level, e.g. ["UG"].')
    days_off: list[DayName] = Field(
        default=[], description="Must not meet on these days, e.g. Fridays free."
    )
    start_after: int | None = Field(
        default=None, ge=0, le=1439, description="Minutes since midnight; no meetings before."
    )
    end_before: int | None = Field(
        default=None, ge=1, le=1440, description="Minutes since midnight; no meetings after."
    )
    requirement: int | None = Field(
        default=None,
        ge=1,
        description="Counts toward this major requirement (a requirement_rules id), including "
        "the rules nested in it.",
    )

    @property
    def has_time_filter(self) -> bool:
        return bool(self.days_off) or self.start_after is not None or self.end_before is not None


class SearchRequest(BaseModel):
    filters: SearchFilters = SearchFilters()
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)


class SearchResponse(BaseModel):
    total: int  # matches across all pages
    page: int
    page_size: int
    courses: list[CourseSummary]


# --- schedule check ------------------------------------------------------------------------------


class SectionRef(BaseModel):
    """A section by its catalog identity. Meeting times are always looked up server-side."""

    term: str  # "2026-2027 Autumn"
    class_id: int


class CourseRef(BaseModel):
    """A course by its listing name, e.g. CS 106B. Details are always looked up server-side."""

    subject: str = Field(max_length=16)
    code: str = Field(max_length=16)


class BusyTimeIn(BaseModel):
    id: str = Field(max_length=64)
    label: str = Field(max_length=40)  # e.g. "Gym"
    days: list[DayName] = Field(min_length=1)
    start_minute: int = Field(ge=0, le=1439)
    end_minute: int = Field(ge=1, le=1440)

    @model_validator(mode="after")
    def _end_after_start(self) -> "BusyTimeIn":
        if self.end_minute <= self.start_minute:
            raise ValueError("end_minute must be after start_minute")
        return self


class ScheduleCheckRequest(BaseModel):
    sections: list[SectionRef] = Field(max_length=50)
    busy_times: list[BusyTimeIn] = Field(default=[], max_length=20)


class ConflictOut(BaseModel):
    section: str  # section key "<term>:<class_id>"
    other: str  # another section key, or a busy time id
    other_is_busy: bool
    days: list[str]  # the days they clash on
    start_minute: int  # the overlapping window
    end_minute: int


class WarningOut(BaseModel):
    kind: Literal["same_course", "same_component"]
    sections: list[str]


class ScheduleCheckResponse(BaseModel):
    valid: bool
    conflicts: list[ConflictOut]
    warnings: list[WarningOut]
    unchecked: list[str]  # sections whose time isn't published yet
    units_min: int
    units_max: int


# --- schedule suggestions ------------------------------------------------------------------------


class SuggestRequest(BaseModel):
    """Find ways to take one course in one term that fit around the plan and busy times."""

    subject: str = Field(max_length=10)
    code: str = Field(max_length=10)
    term: str  # "2026-2027 Autumn"
    sections: list[SectionRef] = Field(default=[], max_length=50)  # the plan for that term
    busy_times: list[BusyTimeIn] = Field(default=[], max_length=20)
    k: int = Field(default=5, ge=1, le=10)


class SuggestOption(BaseModel):
    sections: list[str]  # section keys "<term>:<class_id>", one per kind of section
    unchecked: bool  # part of it has no published time yet, so it couldn't be checked
    early_meetings: int  # meeting-days starting before 9 AM
    late_meetings: int  # meeting-days ending after 6 PM
    new_days: int  # days on campus this adds to the plan


class SuggestResponse(BaseModel):
    options: list[SuggestOption]  # best first; empty if nothing fits


# --- plain-English search ------------------------------------------------------------------------


class ConversationTurn(BaseModel):
    """An earlier search in the same chat: what was asked and the filters it produced."""

    question: str = Field(min_length=1, max_length=500)
    filters: SearchFilters


class NLSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)  # what the student typed
    # Earlier searches in this chat, oldest first, so follow-ups ("only CS ones") refine them.
    history: list[ConversationTurn] = Field(default=[], max_length=5)
    page_size: int = Field(default=10, ge=1, le=50)


class NLSearchResponse(BaseModel):
    question: str
    filters: SearchFilters  # what the AI understood; the page shows these and can reuse them
    results: SearchResponse  # page 1, straight from the database search


# --- calendar sections, accounts, saved calendars ------------------------------------------------


class ProposedSection(BaseModel):
    """Everything the page needs to put a section on (or take it off) the calendar."""

    key: str  # "<term>:<class_id>"
    subject: str
    code: str
    title: str
    term: str
    quarter: Quarter
    section: SectionOut


class GoogleSignIn(BaseModel):
    credential: str = Field(min_length=1, max_length=4096)  # the ID token from Google's button


class Me(BaseModel):
    email: str
    name: str
    picture_url: str | None


class SignInResponse(BaseModel):
    token: str  # our session key; the browser sends it as `Authorization: Bearer <token>`
    user: Me


class PlanIn(BaseModel):
    quarter: Quarter
    sections: list[SectionRef] = Field(max_length=200)
    busy_times: list[BusyTimeIn] = Field(max_length=50)
    cart: list[CourseRef] = Field(default=[], max_length=100)  # the shopping cart


class SavedPlan(BaseModel):
    quarter: Quarter
    sections: list[ProposedSection]  # rebuilt from the catalog on every load
    busy_times: list[BusyTimeIn]
    cart: list[CourseSummary]  # also rebuilt from the catalog


# --- the Profile tab -----------------------------------------------------------------------------


class DepartmentEmail(BaseModel):
    label: str  # "Inquiries"
    email: str


class DirectoryLink(BaseModel):
    label: str  # "Administrative Staff"
    url: str


class DepartmentContacts(BaseModel):
    """A department's contact details, from its Stanford Bulletin "Contact Us" page."""

    name: str  # "Computer Science"
    website: str | None
    address: str | None  # lines separated by newlines
    phone: str | None
    emails: list[DepartmentEmail]
    directories: list[DirectoryLink]
    source_url: str


class Major(BaseModel):
    slug: str  # "computer-science--bachelor-of-science"
    name: str  # "Computer Science"
    degree: Literal["BA", "BS"]
    url: str  # its requirements page in the Bulletin
    contacts: DepartmentContacts


class FoundContact(BaseModel):
    """A named contact Claude found on a stanford.edu page; the server checked that the name and
    email both appear on that page."""

    name: str
    role: str
    email: str
    source_url: str


class ProfileIn(BaseModel):
    major: str | None = Field(default=None, max_length=120)  # a Major slug
    track: str = Field(default="", max_length=120)
    honors: bool | None = None
    graduation: str | None = Field(default=None, pattern=r"^(Autumn|Winter|Spring|Summer) 20\d\d$")


class Profile(BaseModel):
    major: Major | None
    track: str
    honors: bool | None
    graduation: str | None
    found_contacts: list[FoundContact] | None  # None: not looked for since the major was set
