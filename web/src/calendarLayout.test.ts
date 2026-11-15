import { describe, expect, it } from 'vitest'
import type { Meeting, Section } from './api.ts'
import { hourRange, toBlocks, visibleDays } from './calendarLayout.ts'
import type { PlannedSection } from './plan.ts'

function meeting(days: string[], start: number | null, end: number | null): Meeting {
  return { days, start_minute: start, end_minute: end, start_date: null, end_date: null, location: null, instructors: [] }
}

function planned(code: string, meetings: Meeting[]): PlannedSection {
  const section: Section = {
    class_id: Number(code.replace(/\D/g, '')),
    section_number: '01',
    component: 'LEC',
    units_min: 3,
    units_max: 3,
    timing: meetings.some((m) => m.start_minute !== null) ? 'scheduled' : 'tba',
    instruction_mode: 'P',
    enroll_status: 'Open',
    num_enrolled: 0,
    max_enrolled: 10,
    num_waitlist: 0,
    max_waitlist: 0,
    notes: null,
    meetings,
  }
  return { key: code, subject: 'CS', code, title: code, term: '2026-2027 Autumn', quarter: 'Autumn', section }
}

describe('toBlocks', () => {
  it('makes one block per meeting day and skips untimed meetings', () => {
    const blocks = toBlocks([planned('106B', [meeting(['Mon', 'Wed', 'Fri'], 690, 740), meeting([], null, null)])])
    expect(blocks.map((b) => b.day)).toEqual(['Mon', 'Wed', 'Fri'])
    expect(blocks.every((b) => b.columns === 1)).toBe(true)
  })

  it('puts overlapping blocks side by side and leaves others full width', () => {
    const blocks = toBlocks([
      planned('101', [meeting(['Tue'], 600, 680)]),
      planned('102', [meeting(['Tue'], 630, 700)]),
      planned('103', [meeting(['Tue'], 720, 800)]), // after both: its own group
    ])
    const byCode = Object.fromEntries(blocks.map((b) => [b.title.replace('CS ', ''), b]))
    expect([byCode['101'].column, byCode['102'].column]).toEqual([0, 1])
    expect([byCode['101'].columns, byCode['102'].columns]).toEqual([2, 2])
    expect([byCode['103'].column, byCode['103'].columns]).toEqual([0, 1])
  })

  it('treats back-to-back classes as not overlapping', () => {
    const blocks = toBlocks([planned('201', [meeting(['Mon'], 600, 650)]), planned('202', [meeting(['Mon'], 650, 700)])])
    expect(blocks.map((b) => b.columns)).toEqual([1, 1])
  })
})

describe('hourRange and visibleDays', () => {
  it('defaults to 8 AM–6 PM on weekdays', () => {
    expect(hourRange([])).toEqual([8, 18])
    expect(visibleDays([])).toEqual(['Mon', 'Tue', 'Wed', 'Thu', 'Fri'])
  })

  it('widens to fit early, late, and weekend classes', () => {
    const blocks = toBlocks([planned('301', [meeting(['Sat'], 7 * 60 + 30, 21 * 60 + 10)])])
    expect(hourRange(blocks)).toEqual([7, 22])
    expect(visibleDays(blocks)).toEqual(['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'])
  })
})

describe('busy times', () => {
  const gym = { id: 'gym', label: 'Gym', days: ['Mon', 'Wed'], start_minute: 1020, end_minute: 1080 }

  it('draws a busy time on each of its days, side by side with classes it overlaps', () => {
    const blocks = toBlocks([planned('401', [meeting(['Mon'], 1050, 1110)])], [gym])
    const gymBlocks = blocks.filter((b) => b.kind === 'busy')
    expect(gymBlocks.map((b) => [b.day, b.title])).toEqual([
      ['Mon', 'Gym'],
      ['Wed', 'Gym'],
    ])
    expect(blocks.filter((b) => b.day === 'Mon').map((b) => b.columns)).toEqual([2, 2])
  })
})
