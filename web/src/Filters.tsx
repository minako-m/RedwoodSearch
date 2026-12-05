import { type ReactNode, useEffect, useState } from 'react'
import { fetchSubjects, type SearchFilters } from './api.ts'
import { formatTime } from './format.ts'
import { QUARTER_EMOJI, QUARTERS } from './plan.ts'
import { Reveal } from './Reveal.tsx'
import { isEmpty } from './searchFilters.ts'

const WAYS = ['WAY-A-II', 'WAY-AQR', 'WAY-CE', 'WAY-EDP', 'WAY-ER', 'WAY-FR', 'WAY-SI', 'WAY-SMA']
const OTHER_REQUIREMENTS = ['Writing 1', 'Writing 2', 'Language', 'THINK', 'College']
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']
const UNIT_OPTIONS = [1, 2, 3, 4, 5, 6]
const TIME_OPTIONS = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20].map((h) => h * 60)

// Filters that go in the "More filters" panel; used to show how many are active while it's closed.
const MORE_KEYS: (keyof SearchFilters)[] = ['subjects', 'units_min', 'units_max', 'gers', 'days_off', 'start_after', 'end_before']

type Props = { filters: SearchFilters; onChange: (filters: SearchFilters) => void }

export function Filters({ filters, onChange }: Props) {
  const [more, setMore] = useState(false)
  const set = (patch: Partial<SearchFilters>) => onChange({ ...filters, ...patch })
  const toggleIn = (key: 'quarters' | 'gers' | 'days_off' | 'careers', value: string) => {
    const current = filters[key] ?? []
    set({ [key]: current.includes(value) ? current.filter((v) => v !== value) : [...current, value] })
  }
  const moreActive = MORE_KEYS.filter((k) => !isEmpty({ [k]: filters[k] })).length

  return (
    <div className="mb-4 space-y-3 rounded-3xl border border-bark-100 bg-white p-4 shadow-sm">
      <label className="block">
        <span className="sr-only">Search courses</span>
        <input
          type="search"
          value={filters.query ?? ''}
          onChange={(event) => set({ query: event.target.value })}
          placeholder="Search by keyword or course code, e.g. “cognition” or “CS 106B”"
          className="w-full rounded-full border border-bark-200 bg-cream px-4 py-2.5 placeholder:text-bark-400 focus:border-redwood-400 focus:outline-none"
        />
      </label>

      <div className="flex flex-wrap items-center gap-1.5">
        {QUARTERS.map((q) => (
          <Chip key={q} on={filters.quarters?.includes(q) ?? false} onClick={() => toggleIn('quarters', q)}>
            <span aria-hidden="true">{QUARTER_EMOJI[q]} </span>
            {q}
          </Chip>
        ))}
        <span className="mx-1 h-5 w-px bg-bark-100" aria-hidden="true" />
        <Chip on={filters.no_prerequisites ?? false} onClick={() => set({ no_prerequisites: !filters.no_prerequisites })}>
          No prerequisites
        </Chip>
        <Chip
          on={filters.max_course_number === 99}
          onClick={() =>
            set({ max_course_number: filters.max_course_number === 99 ? undefined : 99, min_course_number: undefined })
          }
        >
          Intro (under 100)
        </Chip>
        <Chip
          on={filters.min_course_number === 100}
          onClick={() =>
            set({ min_course_number: filters.min_course_number === 100 ? undefined : 100, max_course_number: undefined })
          }
        >
          100+ level
        </Chip>
        <Chip on={filters.careers?.includes('UG') ?? false} onClick={() => toggleIn('careers', 'UG')}>
          Undergrad only
        </Chip>
        <button
          type="button"
          aria-expanded={more}
          onClick={() => setMore(!more)}
          className="ml-auto cursor-pointer rounded-full px-2 py-1 text-sm font-semibold text-redwood-700 hover:bg-redwood-50"
        >
          {more ? 'Fewer filters' : `More filters${moreActive ? ` (${moreActive})` : ''}`}{' '}
          <span aria-hidden="true" className={`inline-block transition-transform duration-300 ${more ? 'rotate-180' : ''}`}>
            ▾
          </span>
        </button>
      </div>

      <Reveal open={more}>
        <MoreFilters filters={filters} set={set} toggleIn={toggleIn} />
      </Reveal>

      {!isEmpty(filters) && (
        <button
          type="button"
          onClick={() => onChange({})}
          className="animate-enter block cursor-pointer text-sm text-bark-500 underline decoration-bark-200 underline-offset-2 hover:text-bark-700"
        >
          Clear all filters
        </button>
      )}
    </div>
  )
}

function MoreFilters({
  filters,
  set,
  toggleIn,
}: {
  filters: SearchFilters
  set: (patch: Partial<SearchFilters>) => void
  toggleIn: (key: 'gers' | 'days_off', value: string) => void
}) {
  const [subjects, setSubjects] = useState<string[]>([])
  useEffect(() => {
    fetchSubjects().then(setSubjects, () => setSubjects([]))
  }, [])
  const number = (value: string) => (value === '' ? undefined : Number(value))

  return (
    <div className="grid gap-3 border-t border-bark-100 pt-3 text-sm sm:grid-cols-2">
      <Field label="Department">
        <select
          value={filters.subjects?.[0] ?? ''}
          onChange={(event) => set({ subjects: event.target.value ? [event.target.value] : [] })}
          className={SELECT}
        >
          <option value="">Any department</option>
          {subjects.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </Field>

      <Field label="Units">
        <div className="flex items-center gap-2">
          <select
            aria-label="At least units"
            value={filters.units_min ?? ''}
            onChange={(event) => set({ units_min: number(event.target.value) })}
            className={SELECT}
          >
            <option value="">Any</option>
            {UNIT_OPTIONS.map((u) => (
              <option key={u} value={u}>
                {u}
              </option>
            ))}
          </select>
          <span className="text-bark-400">to</span>
          <select
            aria-label="At most units"
            value={filters.units_max ?? ''}
            onChange={(event) => set({ units_max: number(event.target.value) })}
            className={SELECT}
          >
            <option value="">Any</option>
            {UNIT_OPTIONS.map((u) => (
              <option key={u} value={u}>
                {u}
              </option>
            ))}
          </select>
        </div>
      </Field>

      <Field label="Starts after">
        <select
          value={filters.start_after ?? ''}
          onChange={(event) => set({ start_after: number(event.target.value) })}
          className={SELECT}
        >
          <option value="">Any time</option>
          {TIME_OPTIONS.map((m) => (
            <option key={m} value={m}>
              {formatTime(m)}
            </option>
          ))}
        </select>
      </Field>

      <Field label="Ends before">
        <select
          value={filters.end_before ?? ''}
          onChange={(event) => set({ end_before: number(event.target.value) })}
          className={SELECT}
        >
          <option value="">Any time</option>
          {TIME_OPTIONS.map((m) => (
            <option key={m} value={m}>
              {formatTime(m)}
            </option>
          ))}
        </select>
      </Field>

      <Field label="Days off" wide>
        <div className="flex flex-wrap gap-1.5">
          {WEEKDAYS.map((day) => (
            <Chip key={day} on={filters.days_off?.includes(day) ?? false} onClick={() => toggleIn('days_off', day)}>
              No {day}
            </Chip>
          ))}
        </div>
      </Field>

      <Field label="Requirements (any of)" wide>
        <div className="flex flex-wrap gap-1.5">
          {[...WAYS, ...OTHER_REQUIREMENTS].map((ger) => (
            <Chip key={ger} on={filters.gers?.includes(ger) ?? false} onClick={() => toggleIn('gers', ger)}>
              {ger}
            </Chip>
          ))}
        </div>
      </Field>
    </div>
  )
}

const SELECT =
  'rounded-full border border-bark-200 bg-white px-3 py-1.5 text-bark-800 focus:border-redwood-400 focus:outline-none'

function Field({ label, wide, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return (
    <div className={wide ? 'sm:col-span-2' : ''}>
      <div className="mb-1 font-semibold text-bark-600">{label}</div>
      {children}
    </div>
  )
}

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={`cursor-pointer rounded-full border px-3 py-1 font-label text-sm font-semibold transition duration-300 ${
        on
          ? 'border-redwood-600 bg-redwood-600 text-cream shadow-sm shadow-redwood-900/20'
          : 'border-bark-200 bg-white text-bark-600 hover:border-redwood-300 hover:text-redwood-700'
      }`}
    >
      {children}
    </button>
  )
}
