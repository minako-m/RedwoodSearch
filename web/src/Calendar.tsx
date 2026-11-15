import { courseColor, hourRange, toBlocks, visibleDays } from './calendarLayout.ts'
import { componentName, formatTime } from './format.ts'
import { QUARTER_EMOJI, QUARTERS, usePlan } from './plan.ts'

const HOUR_HEIGHT = 44 // pixels per hour

export function Calendar() {
  const { planned, quarter, setQuarter, remove } = usePlan()
  const inQuarter = planned.filter((p) => p.quarter === quarter)
  const blocks = toBlocks(inQuarter)
  const [firstHour, lastHour] = hourRange(blocks)
  const days = visibleDays(blocks)
  const hours = Array.from({ length: lastHour - firstHour }, (_, i) => firstHour + i)
  const untimed = inQuarter.filter((p) => !p.section.meetings.some((m) => m.start_minute !== null))

  return (
    <section aria-label="Weekly calendar" className="rounded-3xl border border-bark-100 bg-white p-4 shadow-sm">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-lg font-extrabold text-redwood-800">My week</h2>
        <span className="text-sm text-bark-500">
          {inQuarter.length} {inQuarter.length === 1 ? 'section' : 'sections'}
        </span>
      </div>

      <div role="tablist" aria-label="Quarter" className="mt-3 grid grid-cols-4 gap-1 rounded-full bg-bark-50 p-1">
        {QUARTERS.map((q) => (
          <button
            key={q}
            type="button"
            role="tab"
            aria-selected={q === quarter}
            onClick={() => setQuarter(q)}
            className={`cursor-pointer rounded-full px-2 py-1 text-xs font-bold transition ${
              q === quarter ? 'bg-redwood-600 text-cream shadow-sm' : 'text-bark-600 hover:bg-bark-100'
            }`}
          >
            <span aria-hidden="true">{QUARTER_EMOJI[q]} </span>
            {q}
          </button>
        ))}
      </div>

      <div className="mt-3 flex text-[11px]">
        <div className="w-9 shrink-0" />
        {days.map((day) => (
          <div key={day} className="flex-1 text-center font-bold text-bark-600">
            {day}
          </div>
        ))}
      </div>
      <div className="relative flex" style={{ height: hours.length * HOUR_HEIGHT }}>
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
              .map((b) => (
                <div
                  key={`${b.item.key}-${b.start}`}
                  title={`${b.item.subject} ${b.item.code} · ${b.item.title}\n${formatTime(b.start)}–${formatTime(b.end)}`}
                  className={`absolute overflow-hidden rounded-lg border-l-4 px-1 py-0.5 text-[10px] leading-tight shadow-sm ${courseColor(b.item.subject, b.item.code)}`}
                  style={{
                    top: ((b.start - firstHour * 60) / 60) * HOUR_HEIGHT,
                    height: Math.max(((b.end - b.start) / 60) * HOUR_HEIGHT - 2, 16),
                    left: `calc(${(b.column / b.columns) * 100}% + 1px)`,
                    width: `calc(${100 / b.columns}% - 2px)`,
                  }}
                >
                  <div className="font-bold">
                    {b.item.subject} {b.item.code}
                  </div>
                  <div className="opacity-80">{componentName(b.item.section.component)}</div>
                </div>
              ))}
          </div>
        ))}
      </div>

      {untimed.length > 0 && (
        <div className="mt-4">
          <h3 className="text-xs font-bold tracking-wide text-bark-500 uppercase">Time TBA or by arrangement</h3>
          <ul className="mt-1 space-y-1 text-sm">
            {untimed.map((p) => (
              <li key={p.key} className="text-bark-700">
                {p.subject} {p.code} · {componentName(p.section.component)} {p.section.section_number}
              </li>
            ))}
          </ul>
        </div>
      )}

      {inQuarter.length === 0 ? (
        <p className="mt-4 rounded-2xl bg-bark-50 px-4 py-3 text-center text-sm text-bark-500">
          Nothing planned for {quarter} yet. Open a course and press <span className="font-bold">+ Add</span> on a
          section. 🌲
        </p>
      ) : (
        <ul className="mt-4 space-y-1 border-t border-bark-100 pt-3 text-sm">
          {inQuarter.map((p) => (
            <li key={p.key} className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate">
                <span className="font-bold text-redwood-800">
                  {p.subject} {p.code}
                </span>{' '}
                <span className="text-bark-600">
                  {componentName(p.section.component)} {p.section.section_number}
                </span>
              </span>
              <button
                type="button"
                onClick={() => remove(p.key)}
                aria-label={`Remove ${p.subject} ${p.code} ${componentName(p.section.component)} ${p.section.section_number}`}
                className="shrink-0 cursor-pointer rounded-full px-2 text-bark-400 hover:bg-bark-100 hover:text-bark-700"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
