import { useEffect, useState } from 'react'
import { type CourseDetail, type Section, type SuggestOption, suggestSchedule, type TermSections } from './api.ts'
import { componentName, formatTime } from './format.ts'
import { planKey, type Quarter, usePlan } from './plan.ts'

type Response = { request: string; options?: SuggestOption[]; error?: string }

// "✨ Find a time that fits": asks the server for ways to take this course this quarter that don't
// clash with the rest of the plan or busy times, and lets the student add one in a click.
export function FindAFit({ course, term }: { course: CourseDetail; term: TermSections }) {
  const plan = usePlan()
  const [open, setOpen] = useState(false)
  const [response, setResponse] = useState<Response | null>(null)

  // Re-ask whenever the plan for this quarter or the busy times change while the panel is open.
  const request = JSON.stringify({
    subject: course.subject,
    code: course.code,
    term: term.term,
    sections: plan.planned.filter((p) => p.term === term.term).map((p) => ({ term: p.term, class_id: p.section.class_id })),
    busy_times: plan.busy,
    k: 5,
  })

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    suggestSchedule(JSON.parse(request), controller.signal)
      .then(({ options }) => setResponse({ request, options }))
      .catch((error: Error) => {
        if (!controller.signal.aborted) setResponse({ request, error: error.message })
      })
    return () => controller.abort()
  }, [open, request])

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="mt-2 cursor-pointer rounded-full border border-redwood-300 bg-white px-3 py-1 text-xs font-bold text-redwood-700 hover:bg-redwood-50"
      >
        ✨ Find a time that fits
      </button>
    )
  }

  const byKey = new Map(term.sections.map((s) => [planKey(term.term, s), s]))
  const loading = response?.request !== request

  function addOption(option: SuggestOption) {
    // Swap: drop this course's sections for this quarter, then add the chosen ones.
    for (const p of plan.planned) {
      if (p.term === term.term && p.subject === course.subject && p.code === course.code) plan.remove(p.key)
    }
    for (const key of option.sections) {
      const section = byKey.get(key)
      if (!section) continue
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
  }

  return (
    <div role="region" aria-label={`Times that fit for ${term.quarter}`} className="animate-enter mt-3 rounded-2xl bg-white p-3">
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="text-base font-bold text-redwood-800">✨ Fits your {term.quarter} week</h4>
        <button type="button" onClick={() => setOpen(false)} className="cursor-pointer text-xs text-bark-400 hover:text-bark-700">
          Close
        </button>
      </div>
      <p className="mt-0.5 text-xs text-bark-500">
        One section of each kind, checked against your other {term.quarter} classes and busy times.
      </p>

      {loading && !response && <p className="mt-2 animate-pulse text-xs text-bark-400">Looking for times…</p>}
      {response?.error && <p className="mt-2 text-xs text-bark-700">{response.error}</p>}
      {response?.options && response.options.length === 0 && (
        <p className="mt-2 text-sm text-bark-600">Nothing fits around your current plan and busy times this quarter.</p>
      )}
      {response?.options && response.options.length > 0 && (
        <ol className={`mt-2 space-y-2 transition-opacity duration-300 ${loading ? 'opacity-60' : ''}`}>
          {response.options.map((option, i) => {
            const onCalendar = option.sections.every((key) => plan.has(key))
            return (
              <li
                key={option.sections.join()}
                style={{ animationDelay: `${i * 50}ms` }}
                className="animate-enter flex flex-wrap items-start justify-between gap-2 rounded-xl bg-bark-50 px-3 py-2">
                <div className="min-w-0 text-sm">
                  <div className="font-label text-xs font-bold text-bark-500">Option {i + 1}</div>
                  {option.sections.map((key) => {
                    const section = byKey.get(key)
                    return section ? <OptionLine key={key} section={section} /> : null
                  })}
                  <Badges option={option} />
                </div>
                {onCalendar ? (
                  <button
                    type="button"
                    onClick={() => option.sections.forEach((key) => plan.remove(key))}
                    aria-label={`Remove option ${i + 1} from calendar`}
                    title="Click to remove from your calendar"
                    className="animate-pop shrink-0 cursor-pointer rounded-full border border-redwood-600 bg-redwood-600 px-3 text-xs leading-6 font-bold whitespace-nowrap text-cream hover:border-redwood-700 hover:bg-redwood-700"
                  >
                    On your calendar <span aria-hidden="true">✕</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => addOption(option)}
                    aria-label={`Add option ${i + 1} to calendar`}
                    className="shrink-0 cursor-pointer rounded-full border border-redwood-300 bg-white px-3 text-xs leading-6 font-bold whitespace-nowrap text-redwood-700 hover:bg-redwood-50"
                  >
                    + Add
                  </button>
                )}
              </li>
            )
          })}
        </ol>
      )}
    </div>
  )
}

function OptionLine({ section }: { section: Section }) {
  const timed = section.meetings.filter((m) => m.start_minute !== null && m.end_minute !== null)
  return (
    <div>
      <span className="font-semibold text-bark-700">
        {componentName(section.component)} {section.section_number}
      </span>{' '}
      <span className="text-bark-600">
        ·{' '}
        {timed.length > 0
          ? timed.map((m) => `${m.days.join(' ')} ${formatTime(m.start_minute ?? 0)}–${formatTime(m.end_minute ?? 0)}`).join(', ')
          : 'Time TBA'}
      </span>
    </div>
  )
}

function Badges({ option }: { option: SuggestOption }) {
  const badges = [
    option.unchecked && 'Part of it is Time TBA, so it can’t be checked yet',
    option.early_meetings > 0 && 'Before 9 AM',
    option.late_meetings > 0 && 'After 6 PM',
    option.new_days > 0 && `+${option.new_days} ${option.new_days === 1 ? 'day' : 'days'} on campus`,
  ].filter(Boolean)
  if (badges.length === 0) return null
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {badges.map((badge) => (
        <span key={String(badge)} className="rounded-full bg-white px-2 text-[11px] leading-5 text-bark-600">
          {badge}
        </span>
      ))}
    </div>
  )
}
