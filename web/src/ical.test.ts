import { describe, expect, it } from 'vitest'
import type { Meeting, Section } from './api.ts'
import { hasCalendarEvents, toICalendar } from './ical.ts'
import type { PlannedSection } from './plan.ts'

const NOW = new Date(Date.UTC(2026, 11, 10, 15, 30, 0))

function meeting(changes: Partial<Meeting>): Meeting {
  return {
    days: ['Tue', 'Thu'],
    start_minute: 630, // 10:30 AM
    end_minute: 710,
    start_date: '2026-09-22', // a Tuesday
    end_date: '2026-12-04',
    location: 'Hewlett Teaching Center, Rm 200',
    instructors: [{ sunet: 'cgregg', name: 'Gregg, C.', role: 'PI' }],
    ...changes,
  }
}

function planned(meetings: Meeting[]): PlannedSection {
  const section: Section = {
    class_id: 1234,
    section_number: '01',
    component: 'LEC',
    units_min: 5,
    units_max: 5,
    timing: 'scheduled',
    instruction_mode: 'P',
    enroll_status: 'Open',
    num_enrolled: 0,
    max_enrolled: 10,
    num_waitlist: 0,
    max_waitlist: 0,
    notes: null,
    meetings,
  }
  return {
    key: '2026-2027 Autumn:1234',
    subject: 'CS',
    code: '106B',
    title: 'Programming Abstractions',
    term: '2026-2027 Autumn',
    quarter: 'Autumn',
    section,
  }
}

// The file with continuation lines joined back up, as a calendar app reads it.
const unfolded = (ics: string) => ics.replaceAll('\r\n ', '')

describe('toICalendar', () => {
  it('makes a weekly event from the first class to the last, in Pacific time', () => {
    const ics = unfolded(toICalendar([planned([meeting({})])], NOW))
    expect(ics).toContain('DTSTART;TZID=America/Los_Angeles:20260922T103000\r\n')
    expect(ics).toContain('DTEND;TZID=America/Los_Angeles:20260922T115000\r\n')
    expect(ics).toContain('RRULE:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261205T075959Z\r\n')
    expect(ics).toContain('SUMMARY:CS 106B Lecture\r\n')
    expect(ics).toContain('LOCATION:Hewlett Teaching Center\\, Rm 200\r\n')
    expect(ics).toContain('DESCRIPTION:Programming Abstractions\\nSection 01\\nInstructors: Gregg\\, C.\r\n')
    expect(ics).toContain('DTSTAMP:20261210T153000Z\r\n')
    expect(ics).toContain('BEGIN:VTIMEZONE\r\nTZID:America/Los_Angeles')
    expect(ics.match(/BEGIN:VEVENT/g)).toHaveLength(1)
  })

  it('starts on the first meeting day, not the first day of the quarter', () => {
    const ics = toICalendar([planned([meeting({ days: ['Fri'] })])], NOW)
    expect(ics).toContain('DTSTART;TZID=America/Los_Angeles:20260925T103000') // Friday Sep 25
  })

  it('skips untimed meetings and keeps one event per timed one', () => {
    const ics = toICalendar(
      [planned([meeting({}), meeting({ days: ['Wed'], start_minute: 900, end_minute: 960 }), meeting({ days: [], start_minute: null, end_minute: null })])],
      NOW,
    )
    expect(ics.match(/BEGIN:VEVENT/g)).toHaveLength(2)
    expect(ics).toContain('UID:2026-2027-Autumn-1234-1@redwoodsearch')
  })

  it('keeps every line within 75 characters, with CRLF line ends', () => {
    const ics = toICalendar([planned([meeting({ location: 'A very long building name '.repeat(6) })])], NOW)
    const lines = ics.split('\r\n')
    expect(lines.every((line) => line.length <= 75)).toBe(true)
    expect(ics.endsWith('END:VCALENDAR\r\n')).toBe(true)
    expect(unfolded(ics)).toContain(`LOCATION:${'A very long building name '.repeat(6)}`)
  })
})

describe('hasCalendarEvents', () => {
  it('is false when nothing has a time', () => {
    expect(hasCalendarEvents([planned([meeting({ start_minute: null, end_minute: null })])])).toBe(false)
    expect(hasCalendarEvents([planned([meeting({})])])).toBe(true)
  })
})
