import { useState } from 'react'
import { BusyTimeForm } from './BusyTimeForm.tsx'
import { hourRange, toBlocks, visibleDays } from './calendarLayout.ts'
import { Logo } from './Logo.tsx'
import { componentName, formatTime, formatUnits } from './format.ts'
import { downloadICalendar, hasCalendarEvents } from './ical.ts'
import { CART_DRAG_TYPE, type PlannedSection, QUARTER_EMOJI, QUARTERS, usePlan } from './plan.ts'
import { useUnitTotal } from './useUnitTotal.ts'

const HOUR_HEIGHT = 44 // pixels per hour

const sectionName = (p: PlannedSection) =>
  `${p.subject} ${p.code} ${componentName(p.section.component)} ${p.section.section_number}`

// Clicking a class (its block or its name in the list) opens it in Browse. A shopping-cart course
// dropped on the calendar goes to `onDropCourse`.
export function Calendar({
  onOpenCourse,
  onDropCourse,
}: {
  onOpenCourse: (subject: string, code: string) => void
  onDropCourse: (course: string) => void
}) {
  const { planned, busy, quarter, setQuarter, remove, addBusy, removeBusy } = usePlan()
  const [addingBusy, setAddingBusy] = useState(false)
  const [dropping, setDropping] = useState(false) // a cart course is being dragged over
  const inQuarter = planned.filter((p) => p.quarter === quarter)
  const units = useUnitTotal(inQuarter)

  const blocks = toBlocks(inQuarter, busy)
  const [firstHour, lastHour] = hourRange(blocks)
  const days = visibleDays(blocks)
  const hours = Array.from({ length: lastHour - firstHour }, (_, i) => firstHour + i)
  const untimed = inQuarter.filter((p) => !p.section.meetings.some((m) => m.start_minute !== null))


  return (
    <section
      aria-label="Weekly calendar"
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes(CART_DRAG_TYPE)) return
        e.preventDefault()
        e.dataTransfer.dropEffect = 'copy'
        setDropping(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropping(false)
      }}
      onDrop={(e) => {
        const course = e.dataTransfer.getData(CART_DRAG_TYPE)
        setDropping(false)
        if (!course) return
        e.preventDefault()
        onDropCourse(course)
      }}
      className={`rounded-3xl border bg-white p-4 shadow-sm transition duration-300 ${
        dropping ? 'border-redwood-400 shadow-md ring-4 ring-redwood-200' : 'border-bark-100'
      }`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="font-display text-2xl font-black text-redwood-800">My week</h2>
        <span className="text-sm text-bark-500">
          {inQuarter.length} {inQuarter.length === 1 ? 'section' : 'sections'}
          {units && <span className="font-bold text-redwood-700"> · {formatUnits(units.min, units.max)}</span>}
        </span>
      </div>

      <div role="tablist" aria-label="Quarter" className="relative mt-3 grid grid-cols-4 gap-1 rounded-full bg-bark-50 p-1">
        {/* One green pill slides under the selected quarter. */}
        <span
          aria-hidden="true"
          className="absolute inset-y-1 left-1 w-[calc((100%-1.25rem)/4)] rounded-full bg-redwood-600 shadow-sm transition-transform duration-500 ease-(--ease-spring)"
          style={{ transform: `translateX(calc(${QUARTERS.indexOf(quarter)} * (100% + 0.25rem)))` }}
        />
        {QUARTERS.map((q) => (
          <button
            key={q}
            type="button"
            role="tab"
            aria-selected={q === quarter}
            onClick={() => setQuarter(q)}
            className={`relative cursor-pointer rounded-full px-2 py-1 font-label text-xs font-bold transition duration-300 ${
              q === quarter ? 'text-cream' : 'text-bark-600 hover:bg-bark-100'
            }`}
          >
            <span aria-hidden="true">{QUARTER_EMOJI[q]} </span>
            {q}
          </button>
        ))}
      </div>

      <div className="mt-3 flex font-label text-[11px]">
        <div className="w-9 shrink-0" />
        {days.map((day) => (
          <div key={day} className="flex-1 text-center font-bold text-bark-600">
            {day}
          </div>
        ))}
      </div>
      <div className="relative flex" style={{ height: hours.length * HOUR_HEIGHT }}>
        {dropping && (
          <div className="animate-pop pointer-events-none absolute inset-0 z-20 grid place-items-center rounded-xl border-2 border-dashed border-redwood-400 bg-redwood-50/70 font-label text-sm font-bold text-redwood-700">
            Drop to try it on your week
          </div>
        )}
        <div className="w-9 shrink-0">
          {hours.map((hour) => (
            <div key={hour} className="-translate-y-1.5 text-right text-[10px] text-bark-400" style={{ height: HOUR_HEIGHT }}>
              {formatTime(hour * 60).replace(':00', '')}&nbsp;
            </div>
          ))}
        </div>
        {days.map((day) => (
          <div key={day} className="relative flex-1 border-l border-bark-100">
            {hours.map((hour) => (
              <div key={hour} className="border-t border-bark-50" style={{ height: HOUR_HEIGHT }} />
            ))}
            {blocks
              .filter((b) => b.day === day)
              .map((b) => {
                const item = b.kind === 'section' ? inQuarter.find((p) => p.key === b.id) : undefined
                const props = {
                  title: `${b.tooltip}\n${formatTime(b.start)}–${formatTime(b.end)}`,
                  className: `animate-pop absolute overflow-hidden rounded-lg px-1 py-0.5 text-left text-[10px] leading-tight shadow-sm ${b.colorClass} ${
                    item
                      ? 'cursor-pointer transition hover:z-10 hover:brightness-95 hover:shadow-md focus-visible:outline-2 focus-visible:outline-redwood-400'
                      : 'border border-dashed'
                  }`,
                  style: {
                    top: ((b.start - firstHour * 60) / 60) * HOUR_HEIGHT,
                    height: Math.max(((b.end - b.start) / 60) * HOUR_HEIGHT - 2, 16),
                    left: `calc(${(b.column / b.columns) * 100}% + 1px)`,
                    width: `calc(${100 / b.columns}% - 2px)`,
                  },
                }
                const content = (
                  <>
                    <div className="font-label font-bold break-words">{b.title}</div>
                    {/* Side-by-side blocks are too narrow for "Lecture"; the code alone fits. */}
                    {b.columns === 1 && b.subtitle && <div className="opacity-80">{b.subtitle}</div>}
                  </>
                )
                const key = `${b.id}-${b.day}-${b.start}`
                return item ? (
                  <button
                    key={key}
                    type="button"
                    aria-label={`Open ${item.subject} ${item.code} in Browse`}
                    onClick={() => onOpenCourse(item.subject, item.code)}
                    {...props}
                  >
                    {content}
                  </button>
                ) : (
                  <div key={key} {...props}>
                    {content}
                  </div>
                )
              })}
          </div>
        ))}
      </div>

      {untimed.length > 0 && (
        <div className="mt-4">
          <h3 className="font-label text-xs font-bold tracking-wide text-bark-500 uppercase">
            Time TBA or by arrangement
          </h3>
          <ul className="mt-1 space-y-1 text-sm">
            {untimed.map((p) => (
              <li key={p.key} className="animate-enter text-bark-700">
                {sectionName(p)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {inQuarter.length === 0 ? (
        <div className="animate-enter mt-4 flex items-center gap-3 rounded-2xl bg-bark-50 px-4 py-3 text-sm text-bark-500">
          <Logo variant="green" decorative className="size-10 shrink-0 opacity-80" />
          <p>
            Nothing planned for {quarter} yet. Open a course and press <span className="font-bold">+ Add</span> on a
            section.
          </p>
        </div>
      ) : (
        <ul className="mt-4 space-y-1 border-t border-bark-100 pt-3 text-sm">
          {inQuarter.map((p) => (
            <li key={p.key} className="animate-enter flex items-center justify-between gap-2">
              <span className="min-w-0 truncate">
                <button
                  type="button"
                  aria-label={`Open ${p.subject} ${p.code} in Browse`}
                  onClick={() => onOpenCourse(p.subject, p.code)}
                  className="cursor-pointer font-label font-bold text-redwood-800 hover:underline"
                >
                  {p.subject} {p.code}
                </button>{' '}
                <span className="text-bark-600">
                  {componentName(p.section.component)} {p.section.section_number}
                </span>
              </span>
              <RemoveButton label={`Remove ${sectionName(p)}`} onClick={() => remove(p.key)} />
            </li>
          ))}
        </ul>
      )}
      {hasCalendarEvents(inQuarter) && <ExportButtons sections={inQuarter} />}

      <div className="mt-4 border-t border-bark-100 pt-3">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-bold text-bark-700">Busy times</h3>
          {!addingBusy && (
            <button
              type="button"
              onClick={() => setAddingBusy(true)}
              className="cursor-pointer rounded-full border border-redwood-300 px-3 text-xs leading-6 font-bold text-redwood-700 hover:bg-redwood-50"
            >
              + Busy time
            </button>
          )}
        </div>
        {addingBusy && (
          <BusyTimeForm
            onAdd={(block) => {
              addBusy(block)
              setAddingBusy(false)
            }}
            onCancel={() => setAddingBusy(false)}
          />
        )}
        {busy.length === 0 && !addingBusy ? (
          <p className="mt-1 text-xs text-bark-400">Block off gym, work, or anything else. They apply to every quarter.</p>
        ) : (
          <ul className="mt-2 space-y-1 text-sm">
            {busy.map((b) => (
              <li key={b.id} className="animate-enter flex items-center justify-between gap-2">
                <span className="min-w-0 truncate">
                  <span className="font-bold text-bark-700">{b.label}</span>{' '}
                  <span className="text-bark-500">
                    {b.days.join(' ')} {formatTime(b.start_minute)}–{formatTime(b.end_minute)}
                  </span>
                </span>
                <RemoveButton label={`Remove busy time ${b.label}`} onClick={() => removeBusy(b.id)} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

const GOOGLE_IMPORT = 'https://calendar.google.com/calendar/r/settings/export'
const EXPORT_BUTTON =
  'cursor-pointer rounded-full border border-redwood-300 px-3 text-xs leading-7 font-bold text-redwood-700 transition hover:bg-redwood-50'

// Google Calendar can't be handed a file from another site, so its button downloads the same .ics
// and opens Google's Import page, where the student picks the file.
function ExportButtons({ sections }: { sections: PlannedSection[] }) {
  const [sentToGoogle, setSentToGoogle] = useState(false)
  const filename = `stanford-classes-${sections[0].term.toLowerCase().replace(/\s+/g, '-')}.ics`
  return (
    <div className="mt-3">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => {
            downloadICalendar(sections, filename)
            window.open(GOOGLE_IMPORT, '_blank', 'noopener')
            setSentToGoogle(true)
          }}
          className={EXPORT_BUTTON}
        >
          📅 Add to Google Calendar
        </button>
        <button type="button" onClick={() => downloadICalendar(sections, filename)} className={EXPORT_BUTTON}>
          ⬇ Download .ics <span className="font-normal text-bark-500">(Apple, Outlook)</span>
        </button>
      </div>
      {sentToGoogle && (
        <p role="status" className="animate-enter mt-2 text-xs text-bark-500">
          In the Google tab, choose <span className="font-bold">{filename}</span> from your downloads and press Import.
        </p>
      )}
    </div>
  )
}

function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="shrink-0 cursor-pointer rounded-full px-2 text-bark-400 hover:bg-bark-100 hover:text-bark-700"
    >
      ✕
    </button>
  )
}
