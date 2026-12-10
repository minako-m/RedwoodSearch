import { componentName } from './format.ts'
import type { PlannedSection } from './plan.ts'

// The calendar as an iCalendar (.ics) file, which Apple Calendar, Outlook, and Google Calendar (via
// Import) all read. Each timed meeting becomes one weekly event from its first class to its last,
// in Stanford's time zone. Class times and dates come straight from the catalog rows.

const ICAL_DAYS: Record<string, string> = { Mon: 'MO', Tue: 'TU', Wed: 'WE', Thu: 'TH', Fri: 'FR', Sat: 'SA', Sun: 'SU' }
const JS_DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const TZID = 'America/Los_Angeles'

// So calendars don't have to know Pacific time's rules themselves.
const PACIFIC = [
  'BEGIN:VTIMEZONE',
  `TZID:${TZID}`,
  'BEGIN:DAYLIGHT',
  'TZOFFSETFROM:-0800',
  'TZOFFSETTO:-0700',
  'TZNAME:PDT',
  'DTSTART:19700308T020000',
  'RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU',
  'END:DAYLIGHT',
  'BEGIN:STANDARD',
  'TZOFFSETFROM:-0700',
  'TZOFFSETTO:-0800',
  'TZNAME:PST',
  'DTSTART:19701101T020000',
  'RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU',
  'END:STANDARD',
  'END:VTIMEZONE',
]

// "2026-09-22" -> a UTC midnight Date, so adding days never trips over daylight saving.
function parseDate(iso: string): Date {
  const [year, month, day] = iso.split('-').map(Number)
  return new Date(Date.UTC(year, month - 1, day))
}

function addDays(date: Date, days: number): Date {
  return new Date(date.getTime() + days * 86_400_000)
}

const ymd = (date: Date) => date.toISOString().slice(0, 10).replaceAll('-', '')
const hm = (minute: number) => `${String(Math.floor(minute / 60)).padStart(2, '0')}${String(minute % 60).padStart(2, '0')}00`

// The first date on or after `start` that falls on one of `days`.
function firstMeeting(start: Date, days: string[], end: Date): Date | null {
  for (let date = start; date <= end; date = addDays(date, 1)) {
    if (days.includes(JS_DAYS[date.getUTCDay()])) return date
  }
  return null
}

function escape(text: string): string {
  return text.replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n')
}

// Lines longer than 75 characters continue on the next line after a space (RFC 5545).
function fold(line: string): string {
  const parts = []
  for (let i = 0; i < line.length; i += 74) parts.push(line.slice(i, i + 74))
  return parts.join('\r\n ')
}

export function toICalendar(sections: PlannedSection[], now: Date = new Date()): string {
  const stamp = now.toISOString().replace(/[-:]/g, '').replace(/\.\d+/, '')
  const events: string[] = []
  for (const p of sections) {
    const name = `${p.subject} ${p.code} ${componentName(p.section.component)}`
    p.section.meetings.forEach((m, i) => {
      if (m.start_minute === null || m.end_minute === null || !m.start_date || !m.end_date) return
      const days = m.days.filter((d) => d in ICAL_DAYS)
      const end = parseDate(m.end_date)
      const first = firstMeeting(parseDate(m.start_date), days, end)
      if (!first) return
      const instructors = m.instructors.map((t) => t.name).join(', ')
      const description = [p.title, `Section ${p.section.section_number}`, instructors && `Instructors: ${instructors}`]
      events.push(
        'BEGIN:VEVENT',
        `UID:${p.term.replace(/\s+/g, '-')}-${p.section.class_id}-${i}@redwoodsearch`,
        `DTSTAMP:${stamp}`,
        `DTSTART;TZID=${TZID}:${ymd(first)}T${hm(m.start_minute)}`,
        `DTEND;TZID=${TZID}:${ymd(first)}T${hm(m.end_minute)}`,
        // UNTIL is in UTC: 07:59 the next morning is still the last day in Pacific time.
        `RRULE:FREQ=WEEKLY;BYDAY=${days.map((d) => ICAL_DAYS[d]).join(',')};UNTIL=${ymd(addDays(end, 1))}T075959Z`,
        `SUMMARY:${escape(name)}`,
        ...(m.location ? [`LOCATION:${escape(m.location)}`] : []),
        `DESCRIPTION:${escape(description.filter(Boolean).join('\n'))}`,
        'END:VEVENT',
      )
    })
  }
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//RedwoodSearch//Calendar//EN', 'CALSCALE:GREGORIAN']
  lines.push('X-WR-CALNAME:Stanford classes', ...PACIFIC, ...events, 'END:VCALENDAR')
  return lines.map(fold).join('\r\n') + '\r\n'
}

// Whether there's anything to put in a calendar file.
export function hasCalendarEvents(sections: PlannedSection[]): boolean {
  return sections.some((p) => p.section.meetings.some((m) => m.start_minute !== null && m.start_date && m.end_date))
}

// Saves the file through the browser's normal download.
export function downloadICalendar(sections: PlannedSection[], filename: string) {
  const url = URL.createObjectURL(new Blob([toICalendar(sections)], { type: 'text/calendar;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
