import { useEffect, useState } from 'react'
import {
  type CourseDetail as Detail,
  type CourseSummary,
  fetchCourse,
  type Meeting,
  type PrereqStatus,
  type Section,
  type TermSections as Term,
} from './api.ts'
import { FindAFit } from './FindAFit.tsx'
import { componentName, formatDate, formatTime, formatUnits } from './format.ts'
import { planKey, QUARTER_EMOJI, type Quarter, usePlan } from './plan.ts'

// Fits both "+ Add" and "Added ✕" on one line, so rows don't change height when toggled; spacers
// in rows without a button use it too, to keep columns aligned.
const ADD_BUTTON_WIDTH = 'w-[4.75rem]'

// Which course and quarter a section row belongs to, so "+ Add" can put it on the calendar.
export type Context = { course: Detail; term: Term }

type State = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; course: Detail }

const PREREQ_BADGES: Record<PrereqStatus, { label: string; className: string }> = {
  none: { label: 'No prerequisites', className: 'bg-redwood-100 text-redwood-800' },
  recommended: { label: 'No required prerequisites', className: 'bg-redwood-50 text-redwood-700' },
  consent: { label: 'Instructor consent required', className: 'bg-bark-100 text-bark-700' },
  required: { label: 'Has prerequisites', className: 'bg-bark-200 text-bark-800' },
}

export function CourseDetail({ subject, code }: { subject: string; code: string }) {
  const [state, setState] = useState<State>({ status: 'loading' })

  useEffect(() => {
    fetchCourse(subject, code)
      .then((course) => setState({ status: 'ready', course }))
      .catch((error: Error) => setState({ status: 'error', message: error.message }))
  }, [subject, code])

  if (state.status === 'loading') return <p className="mt-4 animate-pulse text-sm text-bark-400">Loading…</p>
  if (state.status === 'error') return <p className="mt-4 text-sm text-bark-700">{state.message}</p>

  const { course } = state
  const badge = PREREQ_BADGES[course.prereq.status]
  return (
    <div className="mt-4 space-y-4 text-sm text-bark-700">
      {course.description && <p className="leading-relaxed text-bark-800">{course.description}</p>}

      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${badge.className}`}>{badge.label}</span>
        {course.prereq.text && <span className="text-bark-500 italic">“{course.prereq.text}”</span>}
        <CartButton course={course} />
      </div>
      {course.grading && (
        <p>
          <span className="font-semibold text-bark-600">Grading:</span> {course.grading}
        </p>
      )}

      {course.terms.map((term) => (
        <section key={term.term} className="rounded-xl bg-bark-50 px-4 py-3">
          <h3 className="text-base font-bold text-redwood-800">
            <span aria-hidden="true">{QUARTER_EMOJI[term.quarter]} </span>
            {term.term}
          </h3>
          <TermSections context={{ course, term }} />
          <FindAFit course={course} term={term} />
        </section>
      ))}
    </div>
  )
}

// Above this many sections of one kind (e.g. CS 106B's ~60 discussions), show a summary line instead.
const COLLAPSE_OVER = 3

// A quarter's sections with "+ Add" buttons. The shopping cart shows the same list.
export function TermSections({ context }: { context: Context }) {
  const { sections } = context.term
  const byComponent = new Map<string, Section[]>()
  for (const section of sections.filter((s) => s.timing !== 'arranged')) {
    byComponent.set(section.component, [...(byComponent.get(section.component) ?? []), section])
  }
  const arranged = sections.filter((s) => s.timing === 'arranged')
  return (
    <ul className="mt-2 space-y-1.5">
      {[...byComponent].map(([component, group]) =>
        group.length > COLLAPSE_OVER ? (
          <CollapsedGroup key={component} component={component} sections={group} context={context} />
        ) : (
          group.map((section) => <SectionRow key={section.class_id} section={section} context={context} />)
        ),
      )}
      {arranged.length > 0 && <ArrangedRow sections={arranged} />}
    </ul>
  )
}

function CollapsedGroup({ component, sections, context }: { component: string; sections: Section[]; context: Context }) {
  const [expanded, setExpanded] = useState(false)
  if (expanded)
    return sections.map((section, i) => (
      <SectionRow key={section.class_id} section={section} context={context} delay={Math.min(i, 12) * 25} />
    ))
  return (
    <li className="flex flex-wrap items-baseline gap-x-3">
      <span className={`${ADD_BUTTON_WIDTH} shrink-0`} />
      <span className="w-32 shrink-0 font-semibold text-bark-600">{componentName(component)}</span>
      <button
        type="button"
        onClick={() => setExpanded(true)}
        className="cursor-pointer font-semibold text-redwood-600 underline decoration-redwood-200 underline-offset-2 hover:text-redwood-800"
      >
        Show all {sections.length} sections
      </button>
    </li>
  )
}

// `delay` staggers rows that appear together, after "Show all".
function SectionRow({ section, context, delay }: { section: Section; context: Context; delay?: number }) {
  const timed = section.meetings.filter((m) => m.start_minute !== null)
  const instructors = uniqueNames(section.meetings)
  return (
    <li
      className={`flex flex-wrap items-baseline gap-x-3 ${delay === undefined ? '' : 'animate-enter'}`}
      style={delay === undefined ? undefined : { animationDelay: `${delay}ms` }}
    >
      <AddButton section={section} context={context} />
      <span className="w-32 shrink-0 font-semibold text-bark-600">
        {componentName(section.component)} {section.section_number}
      </span>
      <span className="min-w-0 text-bark-900">
        {timed.length > 0 ? (
          timed.map((m, i) => <MeetingTime key={i} meeting={m} />)
        ) : (
          <span className="text-bark-400 italic">Time TBA</span>
        )}
      </span>
      {instructors.length > 0 && <span className="text-bark-500">{instructors.join(', ')}</span>}
      {section.max_enrolled !== null && section.max_enrolled > 0 && (
        <span className={section.enroll_status === 'Closed' ? 'text-bark-700' : 'text-bark-400'}>
          {section.num_enrolled}/{section.max_enrolled} enrolled
          {section.enroll_status === 'Closed' && ' · Closed'}
        </span>
      )}
      <span className="text-bark-400">{formatUnits(section.units_min, section.units_max)}</span>
    </li>
  )
}

// The course as a course-list row, which is what the shopping cart keeps.
function toSummary(course: Detail): CourseSummary {
  return {
    subject: course.subject,
    code: course.code,
    title: course.title,
    units_min: course.units_min,
    units_max: course.units_max,
    gers: course.gers,
    terms: course.terms.map((t) => t.quarter),
    career: course.career,
    also_listed_as: course.cross_listings,
  }
}

function CartButton({ course }: { course: Detail }) {
  const plan = usePlan()
  const name = `${course.subject} ${course.code}`
  const inCart = plan.inCart(course.subject, course.code)
  return (
    <button
      type="button"
      onClick={() => (inCart ? plan.removeFromCart(course.subject, course.code) : plan.addToCart(toSummary(course)))}
      aria-label={inCart ? `Remove ${name} from cart` : `Add ${name} to cart`}
      className={`ml-auto shrink-0 cursor-pointer rounded-full border px-3 font-label text-xs leading-6 font-bold whitespace-nowrap ${
        inCart
          ? 'animate-pop border-amber-500 bg-amber-400 text-amber-950 hover:bg-amber-500'
          : 'border-amber-400 bg-amber-50 text-amber-900 hover:bg-amber-100'
      }`}
    >
      <span aria-hidden="true">🛒</span> {inCart ? <>In cart <span aria-hidden="true">✕</span></> : 'Add to cart'}
    </button>
  )
}

function AddButton({ section, context }: { section: Section; context: Context }) {
  const plan = usePlan()
  const { course, term } = context
  const key = planKey(term.term, section)
  const label = `${course.subject} ${course.code} ${componentName(section.component)} ${section.section_number}`
  if (plan.has(key)) {
    return (
      <button
        type="button"
        onClick={() => plan.remove(key)}
        aria-label={`Remove ${label} from calendar`}
        className={`${ADD_BUTTON_WIDTH} animate-pop shrink-0 cursor-pointer rounded-full border border-redwood-600 bg-redwood-600 px-2 font-label text-xs leading-5 font-bold whitespace-nowrap text-cream hover:border-redwood-700 hover:bg-redwood-700`}
      >
        Added <span aria-hidden="true">✕</span>
      </button>
    )
  }
  return (
    <button
      type="button"
      onClick={() =>
        plan.add({
          key,
          subject: course.subject,
          code: course.code,
          title: course.title,
          term: term.term,
          quarter: term.quarter as Quarter,
          section,
        })
      }
      aria-label={`Add ${label} to calendar`}
      className={`${ADD_BUTTON_WIDTH} shrink-0 cursor-pointer rounded-full border border-redwood-300 px-2 font-label text-xs leading-5 font-bold whitespace-nowrap text-redwood-700 hover:bg-redwood-50`}
    >
      + Add
    </button>
  )
}

function MeetingTime({ meeting }: { meeting: Meeting }) {
  const { days, start_minute, end_minute, start_date, end_date, location } = meeting
  return (
    <span className="block">
      {days.join(' ')} {start_minute !== null && formatTime(start_minute)}–
      {end_minute !== null && formatTime(end_minute)}
      {start_date && end_date && (
        <span className="text-bark-400">
          {' '}
          ({formatDate(start_date)}–{formatDate(end_date)})
        </span>
      )}
      {location && <span className="text-bark-400"> · {location}</span>}
    </span>
  )
}

// Independent study, thesis, and clerkship sections: one per faculty member, collapsed to one line.
function ArrangedRow({ sections }: { sections: Section[] }) {
  const kinds = [...new Set(sections.map((s) => componentName(s.component)))]
  const names = [...new Set(sections.flatMap((s) => uniqueNames(s.meetings)))]
  const shown = names.slice(0, 5)
  return (
    <li className="flex flex-wrap items-baseline gap-x-3">
      <span className={`${ADD_BUTTON_WIDTH} shrink-0`} />
      <span className="w-32 shrink-0 font-semibold text-bark-600">{kinds.join(', ')}</span>
      <span className="text-bark-700">
        By arrangement{names.length > 0 && ` with ${shown.join(', ')}`}
        {names.length > shown.length && ` and ${names.length - shown.length} more`}
      </span>
    </li>
  )
}

function uniqueNames(meetings: Meeting[]): string[] {
  return [...new Set(meetings.flatMap((m) => m.instructors.filter((i) => i.role !== 'TA').map((i) => i.name)))]
}
