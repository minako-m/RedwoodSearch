import type { BusyTime } from './api.ts'
import { componentName } from './format.ts'
import type { PlannedSection } from './plan.ts'

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'] as const
export const WEEKEND = ['Sat', 'Sun'] as const

export type CalendarBlock = {
  id: string // section key or busy time id (what the conflict checker reports)
  kind: 'section' | 'busy'
  title: string // "CS 106B" or "Gym"
  subtitle: string // "Lecture" (sections only)
  tooltip: string
  colorClass: string
  day: string
  start: number // minutes since midnight
  end: number
  column: number // side-by-side position among overlapping blocks on the same day
  columns: number // how many side-by-side positions that overlapping group needs
}

// Every timed meeting of every planned section, and every busy time, one block per day.
export function toBlocks(planned: PlannedSection[], busy: BusyTime[] = []): CalendarBlock[] {
  const blocks: CalendarBlock[] = []
  for (const item of planned) {
    for (const meeting of item.section.meetings) {
      if (meeting.start_minute === null || meeting.end_minute === null) continue
      for (const day of meeting.days) {
        blocks.push({
          id: item.key,
          kind: 'section',
          title: `${item.subject} ${item.code}`,
          subtitle: componentName(item.section.component),
          tooltip: `${item.subject} ${item.code} · ${item.title}`,
          colorClass: courseColor(item.subject, item.code),
          day,
          start: meeting.start_minute,
          end: meeting.end_minute,
          column: 0,
          columns: 1,
        })
      }
    }
  }
  for (const block of busy) {
    for (const day of block.days) {
      blocks.push({
        id: block.id,
        kind: 'busy',
        title: block.label,
        subtitle: '',
        tooltip: `Busy: ${block.label}`,
        colorClass: 'busy-stripes border-bark-400 text-bark-700',
        day,
        start: block.start_minute,
        end: block.end_minute,
        column: 0,
        columns: 1,
      })
    }
  }
  return layOut(blocks)
}

// Place overlapping blocks side by side so none are hidden. This only decides drawing positions;
// the conflict checker (core/) is what decides real conflicts, for the AI assistant's suggestions.
function layOut(blocks: CalendarBlock[]): CalendarBlock[] {
  const byDay = new Map<string, CalendarBlock[]>()
  for (const block of blocks) byDay.set(block.day, [...(byDay.get(block.day) ?? []), block])

  for (const dayBlocks of byDay.values()) {
    dayBlocks.sort((a, b) => a.start - b.start || a.end - b.end)
    let group: CalendarBlock[] = []
    let groupEnd = -1
    const finish = () => {
      const columns = Math.max(1, ...group.map((b) => b.column + 1))
      for (const b of group) b.columns = columns
    }
    for (const block of dayBlocks) {
      if (block.start >= groupEnd) {
        finish()
        group = []
      }
      const taken = new Set(group.filter((b) => b.end > block.start).map((b) => b.column))
      let column = 0
      while (taken.has(column)) column++
      block.column = column
      group.push(block)
      groupEnd = Math.max(groupEnd, block.end)
    }
    finish()
  }
  return blocks
}

// The hours to draw: 8 AM–6 PM by default, widened to fit every block.
export function hourRange(blocks: CalendarBlock[]): [number, number] {
  const first = Math.min(8 * 60, ...blocks.map((b) => b.start))
  const last = Math.max(18 * 60, ...blocks.map((b) => b.end))
  return [Math.floor(first / 60), Math.ceil(last / 60)]
}

// Weekdays always; Saturday/Sunday only when something meets then.
export function visibleDays(blocks: CalendarBlock[]): string[] {
  return [...WEEKDAYS, ...WEEKEND.filter((day) => blocks.some((b) => b.day === day))]
}

const COURSE_COLORS = [
  'bg-redwood-100 border-redwood-500 text-redwood-900',
  'bg-bark-100 border-bark-500 text-bark-900',
  'bg-lime-100 border-lime-600 text-lime-950',
  'bg-orange-100 border-orange-700 text-orange-950',
  'bg-emerald-100 border-emerald-700 text-emerald-950',
  'bg-amber-100 border-amber-700 text-amber-950',
]

// A stable color per course, so all of a course's sections match.
export function courseColor(subject: string, code: string): string {
  let hash = 0
  for (const char of `${subject} ${code}`) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  return COURSE_COLORS[hash % COURSE_COLORS.length]
}
