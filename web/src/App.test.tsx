import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'
import type { BusyTime, CourseDetail, CourseSummary, ScheduleCheck } from './api.ts'
import { formatTime } from './format.ts'

const COURSES: CourseSummary[] = [
  {
    subject: 'CS',
    code: '106B',
    title: 'Programming Abstractions',
    units_min: 3,
    units_max: 5,
    gers: ['WAY-FR'],
    terms: ['Autumn', 'Spring'],
    career: 'UG',
  },
]

const DETAIL: CourseDetail = {
  ...COURSES[0],
  description: 'Abstraction and recursion.',
  grading: 'Letter or Credit/No Credit',
  final_exam: 'Y',
  remote: false,
  repeatable: false,
  prereq: { status: 'required', text: 'Prerequisite: CS 106A.', courses: ['CS 106A'] },
  cross_listings: ['ENGR 70B'],
  terms: [
    {
      term: '2026-2027 Autumn',
      quarter: 'Autumn',
      sections: [
        {
          class_id: 1,
          section_number: '01',
          component: 'LEC',
          units_min: 5,
          units_max: 5,
          timing: 'scheduled',
          instruction_mode: 'P',
          enroll_status: 'Open',
          num_enrolled: 300,
          max_enrolled: 400,
          num_waitlist: 0,
          max_waitlist: 0,
          notes: null,
          meetings: [
            {
              days: ['Mon', 'Wed', 'Fri'],
              start_minute: 690,
              end_minute: 740,
              start_date: '2026-09-21',
              end_date: '2026-12-04',
              location: null,
              instructors: [{ sunet: 'htiek', name: 'Schwarz, K.', role: 'PI' }],
            },
          ],
        },
        {
          class_id: 2,
          section_number: '01',
          component: 'INS',
          units_min: 1,
          units_max: 5,
          timing: 'arranged',
          instruction_mode: 'IS',
          enroll_status: 'Open',
          num_enrolled: 0,
          max_enrolled: 0,
          num_waitlist: 0,
          max_waitlist: 0,
          notes: null,
          meetings: [
            {
              days: [],
              start_minute: null,
              end_minute: null,
              start_date: null,
              end_date: null,
              location: null,
              instructors: [{ sunet: 'cain', name: 'Cain, J.', role: 'PI' }],
            },
          ],
        },
      ],
    },
  ],
}

type CheckRequest = { sections: { term: string; class_id: number }[]; busy_times: BusyTime[] }

// A stand-in for the server's conflict checker: every busy time conflicts with the first section.
function fakeCheck({ sections, busy_times }: CheckRequest): ScheduleCheck {
  const first = sections[0] && `${sections[0].term}:${sections[0].class_id}`
  const conflicts = busy_times.map((b) => ({
    section: first,
    other: b.id,
    other_is_busy: true,
    days: b.days,
    start_minute: b.start_minute,
    end_minute: b.end_minute,
  }))
  return { valid: conflicts.length === 0, conflicts, warnings: [], unchecked: [], units_min: 3, units_max: 5 }
}

function mockApi(routes: Record<string, unknown>, status = 200) {
  const fetch = vi.fn((path: string, init?: RequestInit) => {
    const body =
      path === '/api/schedule/check' ? fakeCheck(JSON.parse(String(init?.body)) as CheckRequest) : (routes[path] ?? null)
    return Promise.resolve(new Response(JSON.stringify(body), { status }))
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  window.location.hash = ''
})

describe('App', () => {
  it('lists courses from the API', async () => {
    mockApi({ '/api/courses': COURSES })
    render(<App />)
    expect(await screen.findByText('Programming Abstractions')).toBeInTheDocument()
    expect(screen.getByText('CS 106B')).toBeInTheDocument()
    expect(screen.getByText('3–5 units')).toBeInTheDocument()
    expect(screen.getByText('Autumn, Spring')).toBeInTheDocument()
  })

  it('shows an error when the API fails', async () => {
    mockApi({}, 500)
    render(<App />)
    expect(await screen.findByText('Failed to load courses (HTTP 500)')).toBeInTheDocument()
  })

  it('expands a course to show its details', async () => {
    mockApi({ '/api/courses': COURSES, '/api/courses/CS/106B': DETAIL })
    render(<App />)
    const row = await screen.findByRole('button', { name: /Programming Abstractions/ })
    fireEvent.click(row)

    expect(await screen.findByText('Abstraction and recursion.')).toBeInTheDocument()
    expect(row).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('Also listed as ENGR 70B')).toBeInTheDocument()
    expect(screen.getByText(/Prerequisite: CS 106A\./)).toBeInTheDocument()
    expect(screen.getByText('Lecture 01')).toBeInTheDocument()
    expect(screen.getByText(/Mon Wed Fri 11:30 AM/)).toBeInTheDocument()
    expect(screen.getByText('300/400 enrolled')).toBeInTheDocument()
    expect(screen.getByText('By arrangement with Cain, J.')).toBeInTheDocument()
  })
})

describe('CourseDetail', () => {
  it('collapses many sections of one kind until asked', async () => {
    const lecture = DETAIL.terms[0].sections[0]
    const discussions = Array.from({ length: 5 }, (_, i) => ({
      ...lecture,
      class_id: 100 + i,
      component: 'DIS',
      section_number: `0${i + 2}`,
    }))
    const detail = { ...DETAIL, terms: [{ ...DETAIL.terms[0], sections: [lecture, ...discussions] }] }
    mockApi({ '/api/courses': COURSES, '/api/courses/CS/106B': detail })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))

    fireEvent.click(await screen.findByRole('button', { name: 'Show all 5 sections' }))
    expect(screen.getByText('Discussion 02')).toBeInTheDocument()
    expect(screen.getByText('Discussion 06')).toBeInTheDocument()
  })
})

describe('Calendar', () => {
  it('starts empty and shows an added section on the calendar', async () => {
    mockApi({ '/api/courses': COURSES, '/api/courses/CS/106B': DETAIL })
    render(<App />)
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(within(calendar).getByText(/Nothing planned for Autumn yet/)).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))

    // One block per meeting day (Mon, Wed, Fri), plus the entry in the list under the grid.
    expect(within(calendar).getAllByText('CS 106B')).toHaveLength(4)
    expect(within(calendar).getByText('1 section')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove CS 106B Lecture 01 from calendar' })).toHaveTextContent('Added')
    expect(JSON.parse(localStorage.getItem('redwoodsearch.plan.v1') ?? '[]')).toHaveLength(1)

    fireEvent.click(within(calendar).getByRole('button', { name: 'Remove CS 106B Lecture 01' }))
    expect(within(calendar).getByText(/Nothing planned for Autumn yet/)).toBeInTheDocument()
  })

  it('shows the unit total from the checker', async () => {
    const fetch = mockApi({ '/api/courses': COURSES, '/api/courses/CS/106B': DETAIL })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))

    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(await within(calendar).findByText('· 3–5 units')).toBeInTheDocument()
    const lastCheck = fetch.mock.calls.filter(([path]) => path === '/api/schedule/check').at(-1)
    const sent = JSON.parse(String(lastCheck?.[1]?.body)) as CheckRequest
    expect(sent.sections).toEqual([{ term: '2026-2027 Autumn', class_id: 1 }]) // ids only, never times
  })

  it('shows no conflict UI on the calendar, even when the checker reports one', async () => {
    mockApi({ '/api/courses': COURSES, '/api/courses/CS/106B': DETAIL })
    localStorage.setItem(
      'redwoodsearch.busy.v1',
      JSON.stringify([{ id: 'gym', label: 'Gym', days: ['Mon'], start_minute: 690, end_minute: 740 }]),
    )
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))

    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    await within(calendar).findByText('· 3–5 units')
    expect(within(calendar).queryByText(/overlaps|conflict|⚠️/i)).not.toBeInTheDocument()
  })

  it('adds a labeled busy time to the calendar', async () => {
    mockApi({ '/api/courses': COURSES })
    render(<App />)

    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    fireEvent.click(within(calendar).getByRole('button', { name: '+ Busy time' }))
    const form = within(calendar).getByRole('form', { name: 'Add busy time' })
    expect(within(form).getByRole('button', { name: 'Add busy time' })).toBeDisabled() // no day picked yet
    fireEvent.change(within(form).getByPlaceholderText(/Gym/), { target: { value: 'Gym' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Mon' }))
    fireEvent.change(within(form).getByLabelText('From'), { target: { value: '11:00' } })
    fireEvent.change(within(form).getByLabelText('To'), { target: { value: '12:00' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Add busy time' }))

    expect(within(calendar).getByText('Mon 11:00 AM–12:00 PM')).toBeInTheDocument()
    expect(within(calendar).getAllByText('Gym')).toHaveLength(2) // the block on Monday + the list entry
    expect(JSON.parse(localStorage.getItem('redwoodsearch.busy.v1') ?? '[]')).toEqual([
      expect.objectContaining({ label: 'Gym', days: ['Mon'], start_minute: 660, end_minute: 720 }),
    ])

    fireEvent.click(within(calendar).getByRole('button', { name: 'Remove busy time Gym' }))
    expect(within(calendar).queryByText('Gym')).not.toBeInTheDocument()
  })

  it('switches quarters', async () => {
    mockApi({ '/api/courses': COURSES })
    render(<App />)
    fireEvent.click(screen.getByRole('tab', { name: /Winter/ }))
    expect(screen.getByRole('tab', { name: /Winter/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText(/Nothing planned for Winter yet/)).toBeInTheDocument()
  })
})

describe('Navigation', () => {
  it('switches to the AI assistant tab, keeping the calendar', async () => {
    mockApi({ '/api/courses': COURSES })
    render(<App />)
    fireEvent.click(screen.getByRole('tab', { name: /AI assistant/ }))

    expect(screen.getByRole('region', { name: 'AI assistant' })).toBeInTheDocument()
    expect(screen.queryByText('Browse courses', { selector: 'h1' })).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Weekly calendar' })).toBeInTheDocument()
  })

  it('the assistant says it is not connected yet', async () => {
    mockApi({ '/api/courses': COURSES })
    window.location.hash = '#assistant'
    render(<App />)
    fireEvent.change(screen.getByLabelText('Message the AI assistant'), { target: { value: 'a cognition class' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    expect(screen.getByText('a cognition class')).toBeInTheDocument()
    expect(screen.getByText(/I'm not connected yet/)).toBeInTheDocument()
  })
})

describe('formatTime', () => {
  it('formats minutes since midnight', () => {
    expect(formatTime(0)).toBe('12:00 AM')
    expect(formatTime(690)).toBe('11:30 AM')
    expect(formatTime(720)).toBe('12:00 PM')
    expect(formatTime(980)).toBe('4:20 PM')
  })
})
