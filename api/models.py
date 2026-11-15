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


# --- schedule check ------------------------------------------------------------------------------

DayName = Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class SectionRef(BaseModel):
    """A section by its catalog identity. Meeting times are always looked up server-side."""

    term: str  # "2026-2027 Autumn"
    class_id: int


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
