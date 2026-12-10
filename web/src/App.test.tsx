import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'
import type { BusyTime, CourseDetail, CourseSummary, ScheduleCheck, SearchResults } from './api.ts'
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
    also_listed_as: ['ENGR 70B'],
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

// The fake suggester's default: CS 106B's lecture (section class_id 1 in DETAIL) is the one option.
const DEFAULT_SUGGESTIONS = {
  options: [{ sections: ['2026-2027 Autumn:1'], unchecked: false, early_meetings: 0, late_meetings: 0, new_days: 3 }],
}

// What the server's /api/search returns: the AI's filters (unset ones as null) and page 1 of results.
const AI_RESULT = {
  question: 'intro cs, no prereqs',
  filters: {
    query: null, subjects: ['CS'], quarters: [], units_min: null, units_max: null, gers: [],
    no_prerequisites: true, max_course_number: 99, careers: [], days_off: [], start_after: null, end_before: null,
  },
  results: { total: 45, page: 1, page_size: 10, courses: [COURSES[0]] },
}

const CHAT_SEARCH = { reply: 'Here are some intro CS classes.', search: AI_RESULT, proposal: null }

const GYM = { id: 'gym', label: 'Gym', days: ['Mon'], start_minute: 1020, end_minute: 1080 }

const CS107_LECTURE = {
  ...DETAIL.terms[0].sections[0],
  class_id: 7,
  meetings: [{ ...DETAIL.terms[0].sections[0].meetings[0], days: ['Tue', 'Thu'], start_minute: 810, end_minute: 890 }],
}

// The assistant proposing: remove CS 106B's lecture, add CS 107's (already checked by the server).
const CHAT_PROPOSAL = {
  reply: 'I proposed swapping CS 106B for CS 107. Click Apply to make the change.',
  search: null,
  proposal: {
    term: '2026-2027 Autumn',
    quarter: 'Autumn',
    remove: [{ key: '2026-2027 Autumn:1', subject: 'CS', code: '106B', title: 'Programming Abstractions', term: '2026-2027 Autumn', quarter: 'Autumn', section: DETAIL.terms[0].sections[0] }],
    add: [{ key: '2026-2027 Autumn:7', subject: 'CS', code: '107', title: 'Computer Organization and Systems', term: '2026-2027 Autumn', quarter: 'Autumn', section: CS107_LECTURE }],
    units_min: 3,
    units_max: 5,
    checked: false,
    notes: [],
  },
}

type ChatSent = { message: string; quarter: string; plan: unknown[]; busy_times: unknown[]; history: unknown[] }

type SearchRequest = { filters: Record<string, unknown>; page: number; page_size: number }

// A stand-in for the server's search: always the same courses, with a configurable total.
function fakeSearch({ page, page_size }: SearchRequest, total = COURSES.length): SearchResults {
  return { total, page, page_size, courses: COURSES }
}

const STUDENT = { email: 'student@stanford.edu', name: 'Sam Student', picture_url: null }
const SESSION = { token: 'session-key', user: STUDENT }
const EMPTY_PLAN = { quarter: 'Autumn', sections: [], busy_times: [], cart: [] }
const SIGNED_IN_ROUTES: Record<string, unknown> = {
  '/api/me': STUDENT,
  '/api/plan': EMPTY_PLAN,
  '/api/auth/config': { google_client_id: 'test-client-id' },
}

function mockApi(routes: Record<string, unknown>, status = 200, searchTotal?: number) {
  routes = { ...SIGNED_IN_ROUTES, ...routes }
  const fetch = vi.fn((path: string, init?: RequestInit) => {
    const sent = init?.body ? JSON.parse(String(init.body)) : null
    // Account routes answer normally even in the "server error" tests.
    if (path in SIGNED_IN_ROUTES) return Promise.resolve(new Response(JSON.stringify(routes[path])))
    const body =
      path === '/api/schedule/check'
        ? fakeCheck(sent as CheckRequest)
        : path === '/api/courses/search'
          ? fakeSearch(sent as SearchRequest, searchTotal)
          : path === '/api/schedule/suggest'
            ? (routes[path] ?? DEFAULT_SUGGESTIONS)
            : (routes[path] ?? null)
    return Promise.resolve(new Response(JSON.stringify(body), { status }))
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

// The body of the most recent request to `path`.
function lastSent<T>(fetch: ReturnType<typeof mockApi>, path: string): T {
  const call = fetch.mock.calls.filter(([p]) => p === path).at(-1)
  return JSON.parse(String(call?.[1]?.body)) as T
}

// Calendars saved to the account (PUT /api/plan), oldest first.
function savedPlans(
  fetch: ReturnType<typeof mockApi>,
): { quarter: string; sections: unknown[]; busy_times: unknown[]; cart: unknown[] }[] {
  return fetch.mock.calls.filter(([p, init]) => p === '/api/plan' && init?.method === 'PUT').map(([, init]) => JSON.parse(String(init?.body)))
}

// Most tests are about the app itself, so start there, signed in; the landing page and sign-in tests
// reset this.
beforeEach(() => {
  window.location.hash = '#browse'
  localStorage.setItem('redwoodsearch.session.v1', JSON.stringify(SESSION))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  window.location.hash = ''
})

describe('App', () => {
  it('lists courses from the API', async () => {
    mockApi({})
    render(<App />)
    expect(await screen.findByText('Programming Abstractions')).toBeInTheDocument()
    expect(screen.getByText('CS 106B')).toBeInTheDocument()
    expect(screen.getByText('3–5 units')).toBeInTheDocument()
    expect(screen.getByText('Autumn, Spring')).toBeInTheDocument()
    expect(screen.getByText('Also listed as ENGR 70B')).toBeInTheDocument() // cross-listing, shown once
  })

  it('shows an error when the API fails', async () => {
    mockApi({}, 500)
    render(<App />)
    expect(await screen.findByText('Failed to load courses (HTTP 500)')).toBeInTheDocument()
  })

  it('expands a course to show its details', async () => {
    mockApi({ '/api/courses/CS/106B': DETAIL })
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

describe('Search and paging', () => {
  it('shows the catalog count with no filters, and a match count with filters', async () => {
    mockApi({}, 200, 8851)
    render(<App />)
    expect(await screen.findByText('8,851 courses offered in 2026–27')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'No prerequisites' }))
    expect(await screen.findByText('8,851 courses match')).toBeInTheDocument()
  })

  it('"Intro" and "100+ level" exclude each other', async () => {
    const fetch = mockApi({})
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Intro (under 100)' }))
    fireEvent.click(screen.getByRole('button', { name: '100+ level' }))
    await waitFor(() =>
      expect(lastSent<SearchRequest>(fetch, '/api/courses/search').filters).toEqual({ min_course_number: 100 }),
    )
    expect(screen.getByRole('button', { name: 'Intro (under 100)' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('sends chip filters and resets to page 1', async () => {
    const fetch = mockApi({}, 200, 45)
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Next →' }))
    await waitFor(() => expect(lastSent<SearchRequest>(fetch, '/api/courses/search').page).toBe(2))

    fireEvent.click(screen.getByRole('button', { name: /Winter/ }))
    fireEvent.click(screen.getByRole('button', { name: 'No prerequisites' }))
    fireEvent.click(screen.getByRole('button', { name: 'Intro (under 100)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Undergrad only' }))
    await waitFor(() =>
      expect(lastSent<SearchRequest>(fetch, '/api/courses/search')).toEqual({
        filters: { quarters: ['Winter'], no_prerequisites: true, max_course_number: 99, careers: ['UG'] },
        page: 1,
        page_size: 20,
      }),
    )
    expect(screen.getByRole('button', { name: 'No prerequisites' })).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(screen.getByRole('button', { name: 'Clear all filters' }))
    await waitFor(() => expect(lastSent<SearchRequest>(fetch, '/api/courses/search').filters).toEqual({}))
  })

  it('searches the typed keyword, trimmed', async () => {
    const fetch = mockApi({})
    render(<App />)
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search courses' }), { target: { value: '  cognition ' } })
    await waitFor(() =>
      expect(lastSent<SearchRequest>(fetch, '/api/courses/search').filters).toEqual({ query: 'cognition' }),
    )
  })

  it('sends the "More filters" choices', async () => {
    const fetch = mockApi({ '/api/subjects': ['CS', 'PSYCH'] })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /More filters/ }))
    fireEvent.change(await screen.findByLabelText('At least units'), { target: { value: '3' } })
    fireEvent.change(screen.getByLabelText('At most units'), { target: { value: '4' } })
    fireEvent.click(screen.getByRole('button', { name: 'No Fri' }))
    fireEvent.click(screen.getByRole('button', { name: 'WAY-SI' }))
    await waitFor(() =>
      expect(lastSent<SearchRequest>(fetch, '/api/courses/search').filters).toEqual({
        units_min: 3,
        units_max: 4,
        days_off: ['Fri'],
        gers: ['WAY-SI'],
      }),
    )
  })

  it('pages with Previous/Next and shows where you are', async () => {
    const fetch = mockApi({}, 200, 45)
    render(<App />)
    expect(await screen.findByText('Page 1 of 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '← Previous' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Next →' }))
    expect(await screen.findByText('Page 2 of 3')).toBeInTheDocument()
    expect(lastSent<SearchRequest>(fetch, '/api/courses/search')).toMatchObject({ page: 2, page_size: 20 })
  })

  it('has no page controls when everything fits on one page', async () => {
    mockApi({})
    render(<App />)
    await screen.findByText('Programming Abstractions')
    expect(screen.queryByRole('navigation', { name: 'Pages' })).not.toBeInTheDocument()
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
    mockApi({ '/api/courses/CS/106B': detail })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))

    fireEvent.click(await screen.findByRole('button', { name: 'Show all 5 sections' }))
    expect(screen.getByText('Discussion 02')).toBeInTheDocument()
    expect(screen.getByText('Discussion 06')).toBeInTheDocument()
  })
})

describe('Calendar', () => {
  it('starts empty and shows an added section on the calendar', async () => {
    const fetch = mockApi({ '/api/courses/CS/106B': DETAIL })
    render(<App />)
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(within(calendar).getByText(/Nothing planned for Autumn yet/)).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))

    // One block per meeting day (Mon, Wed, Fri), plus the entry in the list under the grid.
    expect(within(calendar).getAllByText('CS 106B')).toHaveLength(4)
    expect(within(calendar).getByText('1 section')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove CS 106B Lecture 01 from calendar' })).toHaveTextContent('Added ✕')
    await waitFor(() => expect(savedPlans(fetch).at(-1)?.sections).toEqual([{ term: '2026-2027 Autumn', class_id: 1 }]), {
      timeout: 2000,
    }) // saved to the account, as ids only

    fireEvent.click(within(calendar).getByRole('button', { name: 'Remove CS 106B Lecture 01' }))
    expect(within(calendar).getByText(/Nothing planned for Autumn yet/)).toBeInTheDocument()
  })

  it('shows the unit total from the checker', async () => {
    const fetch = mockApi({ '/api/courses/CS/106B': DETAIL })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))

    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(await within(calendar).findByText('· 3–5 units')).toBeInTheDocument()
    const sent = lastSent<CheckRequest>(fetch, '/api/schedule/check')
    expect(sent.sections).toEqual([{ term: '2026-2027 Autumn', class_id: 1 }]) // ids only, never times
  })

  it('shows no conflict UI on the calendar, even when the checker reports one', async () => {
    mockApi({ '/api/courses/CS/106B': DETAIL })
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
    const fetch = mockApi({})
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
    await waitFor(
      () =>
        expect(savedPlans(fetch).at(-1)?.busy_times).toEqual([
          expect.objectContaining({ label: 'Gym', days: ['Mon'], start_minute: 660, end_minute: 720 }),
        ]),
      { timeout: 2000 },
    )

    fireEvent.click(within(calendar).getByRole('button', { name: 'Remove busy time Gym' }))
    expect(within(calendar).queryByText('Gym')).not.toBeInTheDocument()
  })

  it('opens a class clicked on the calendar in Browse', async () => {
    const fetch = mockApi({ '/api/courses/CS/106B': DETAIL })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))
    fireEvent.click(screen.getByRole('tab', { name: /AI assistant/ }))

    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    fireEvent.click(within(calendar).getAllByRole('button', { name: 'Open CS 106B in Browse' })[0])

    expect(screen.getByRole('heading', { name: 'Browse courses' })).toBeVisible()
    await waitFor(() => expect(lastSent<SearchRequest>(fetch, '/api/courses/search').filters).toEqual({ query: 'CS 106B' }))
    expect(await screen.findByRole('button', { name: /Programming Abstractions/ })).toHaveAttribute('aria-expanded', 'true')
  })

  it('switches quarters', async () => {
    mockApi({})
    render(<App />)
    fireEvent.click(screen.getByRole('tab', { name: /Winter/ }))
    expect(screen.getByRole('tab', { name: /Winter/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText(/Nothing planned for Winter yet/)).toBeInTheDocument()
  })
})

describe('Find a time that fits', () => {
  type SuggestRequest = { subject: string; code: string; term: string; sections: unknown[]; busy_times: unknown[] }

  it('shows suggestions, adds one to the calendar, and marks it as added', async () => {
    const fetch = mockApi({ '/api/courses/CS/106B': DETAIL })
    localStorage.setItem(
      'redwoodsearch.busy.v1',
      JSON.stringify([{ id: 'gym', label: 'Gym', days: ['Tue'], start_minute: 780, end_minute: 900 }]),
    )
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: '✨ Find a time that fits' }))

    const panel = await screen.findByRole('region', { name: 'Times that fit for Autumn' })
    expect(await within(panel).findByText('Option 1')).toBeInTheDocument()
    expect(within(panel).getByText('Lecture 01')).toBeInTheDocument()
    expect(within(panel).getByText(/Mon Wed Fri 11:30 AM–12:20 PM/)).toBeInTheDocument()
    expect(within(panel).getByText('+3 days on campus')).toBeInTheDocument()

    const sent = lastSent<SuggestRequest>(fetch, '/api/schedule/suggest')
    expect(sent).toMatchObject({ subject: 'CS', code: '106B', term: '2026-2027 Autumn', sections: [] })
    expect(sent.busy_times).toEqual([expect.objectContaining({ label: 'Gym' })])

    fireEvent.click(within(panel).getByRole('button', { name: 'Add option 1 to calendar' }))
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(within(calendar).getByText('1 section')).toBeInTheDocument()
    expect(await within(panel).findByRole('button', { name: 'Remove option 1 from calendar' })).toHaveTextContent('On your calendar ✕')
    // The plan changed, so it asks again with the new plan.
    await waitFor(() =>
      expect(lastSent<SuggestRequest>(fetch, '/api/schedule/suggest').sections).toEqual([
        { term: '2026-2027 Autumn', class_id: 1 },
      ]),
    )

    // Clicking it again takes it back off the calendar.
    fireEvent.click(within(panel).getByRole('button', { name: 'Remove option 1 from calendar' }))
    expect(within(calendar).getByText(/Nothing planned for Autumn yet/)).toBeInTheDocument()
    expect(within(panel).getByRole('button', { name: 'Add option 1 to calendar' })).toBeInTheDocument()
  })

  it('the "✓ Added" button on a section removes it when clicked again', async () => {
    mockApi({ '/api/courses/CS/106B': DETAIL })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove CS 106B Lecture 01 from calendar' }))
    expect(screen.getByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' })).toHaveTextContent('+ Add')
    expect(screen.getByText(/Nothing planned for Autumn yet/)).toBeInTheDocument()
  })

  it('says so when nothing fits', async () => {
    mockApi({ '/api/courses/CS/106B': DETAIL, '/api/schedule/suggest': { options: [] } })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: '✨ Find a time that fits' }))
    expect(await screen.findByText(/Nothing fits around your current plan/)).toBeInTheDocument()
  })
})

describe('Landing page', () => {
  beforeEach(() => {
    window.location.hash = ''
  })

  it('opens on the landing page with the color logo, and no app chrome', () => {
    mockApi({})
    render(<App />)
    const welcome = screen.getByRole('region', { name: 'Welcome' })
    expect(within(welcome).getByRole('heading', { level: 1, name: 'RedwoodSearch' })).toBeVisible()
    expect(welcome.querySelector('img[src="/brand/logo-color.png"]')).not.toBeNull()
    expect(welcome.querySelector('img[src="/brand/redwoods.jpg"]')).not.toBeNull()
    expect(screen.getByRole('region', { name: 'Weekly calendar', hidden: true })).not.toBeVisible()
  })

  it('"Browse courses" opens the browse tab', async () => {
    mockApi({})
    render(<App />)
    fireEvent.click(screen.getByRole('link', { name: 'Browse courses' }))
    expect(screen.queryByRole('region', { name: 'Welcome' })).not.toBeInTheDocument()
    expect(await screen.findByText('Programming Abstractions')).toBeVisible()
    expect(screen.getByRole('region', { name: 'Weekly calendar' })).toBeVisible()
  })

  it('"Ask the AI assistant" opens the assistant tab', () => {
    mockApi({})
    render(<App />)
    fireEvent.click(screen.getByRole('link', { name: /Ask the AI assistant/ }))
    expect(screen.getByRole('region', { name: 'AI assistant' })).toBeVisible()
  })

  it('the nav bar logo goes back home, keeping your search', async () => {
    const fetch = mockApi({})
    window.location.hash = '#browse'
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'No prerequisites' }))
    fireEvent.click(screen.getByRole('link', { name: 'RedwoodSearch' }))
    expect(screen.getByRole('region', { name: 'Welcome' })).toBeVisible()

    fireEvent.click(screen.getByRole('link', { name: 'Browse courses' }))
    expect(screen.getByRole('button', { name: 'No prerequisites' })).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() =>
      expect(lastSent<SearchRequest>(fetch, '/api/courses/search').filters).toEqual({ no_prerequisites: true }),
    )
  })
})

describe('Logos', () => {
  it('uses the white logo on dark green and the green logo on light backgrounds', async () => {
    mockApi({})
    window.location.hash = '#assistant'
    const { container } = render(<App />)
    const nav = container.querySelector('nav')
    expect(nav?.querySelector('img')?.getAttribute('src')).toBe('/brand/logo-white.png')
    const chat = screen.getByRole('region', { name: 'AI assistant' })
    expect(chat.querySelector('img')?.getAttribute('src')).toBe('/brand/logo-white.png') // avatar on green
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(calendar.querySelector('img')?.getAttribute('src')).toBe('/brand/logo-green.png') // empty state
  })
})

describe('Navigation', () => {
  it('switches to the AI assistant tab, keeping the calendar', async () => {
    mockApi({})
    render(<App />)
    fireEvent.click(screen.getByRole('tab', { name: /AI assistant/ }))

    expect(screen.getByRole('region', { name: 'AI assistant' })).toBeVisible()
    // The browse tab stays mounted (so your search survives a tab switch) but is hidden.
    expect(screen.getByText('Browse courses', { selector: 'h1' })).not.toBeVisible()
    expect(screen.getByRole('region', { name: 'Weekly calendar' })).toBeVisible()
  })

  it('the assistant replies, and shows search results as real course cards', async () => {
    const fetch = mockApi({ '/api/chat': CHAT_SEARCH })
    window.location.hash = '#assistant'
    render(<App />)
    fireEvent.change(screen.getByLabelText('Message the AI assistant'), { target: { value: '  intro cs, no prereqs ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    expect(screen.getByText('intro cs, no prereqs')).toBeInTheDocument()
    expect(await screen.findByText(CHAT_SEARCH.reply)).toBeInTheDocument()
    const reply = screen.getByRole('generic', { name: 'Search results' })
    const chips = within(within(reply).getByRole('list', { name: 'Filters' })).getAllByRole('listitem')
    expect(chips.map((c) => c.textContent)).toEqual(['CS', 'No prerequisites', 'Intro (under 100)'])
    expect(within(reply).getByText(/45 courses match; here are the first 1/)).toBeInTheDocument()
    expect(within(reply).getByText('Programming Abstractions')).toBeInTheDocument()
    expect(lastSent<ChatSent>(fetch, '/api/chat')).toEqual({
      message: 'intro cs, no prereqs',
      quarter: 'Autumn',
      plan: [],
      busy_times: [],
      history: [],
    })
  })

  it('sends the plan, busy times, and earlier messages; Start over forgets the messages', async () => {
    localStorage.setItem('redwoodsearch.busy.v1', JSON.stringify([GYM]))
    const fetch = mockApi({ '/api/courses/CS/106B': DETAIL, '/api/chat': CHAT_SEARCH })
    render(<App />)
    // Put CS 106B's lecture on the calendar first.
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))
    fireEvent.click(screen.getByRole('tab', { name: /AI assistant/ }))

    const ask = async (text: string) => {
      fireEvent.change(screen.getByLabelText('Message the AI assistant'), { target: { value: text } })
      fireEvent.click(screen.getByRole('button', { name: 'Send' }))
      await waitFor(() => expect(screen.queryByText('Thinking…')).not.toBeInTheDocument())
    }
    await ask('ML classes in winter')
    expect(lastSent<ChatSent>(fetch, '/api/chat')).toMatchObject({
      plan: [{ term: '2026-2027 Autumn', class_id: 1 }],
      busy_times: [GYM],
      history: [],
    })
    await ask('only those in the CS department')
    expect(lastSent<ChatSent>(fetch, '/api/chat').history).toEqual([
      { role: 'student', text: 'ML classes in winter' },
      { role: 'assistant', text: CHAT_SEARCH.reply },
    ])

    fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
    expect(screen.queryByText('ML classes in winter')).not.toBeInTheDocument()
    await ask('poetry')
    expect(lastSent<ChatSent>(fetch, '/api/chat').history).toEqual([])
  })

  it('a proposal changes the calendar only when Apply is clicked', async () => {
    mockApi({ '/api/courses/CS/106B': DETAIL, '/api/chat': CHAT_PROPOSAL })
    render(<App />)
    // Start with CS 106B's lecture planned; the proposal swaps it for CS 107's.
    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B Lecture 01 to calendar' }))
    fireEvent.click(screen.getByRole('tab', { name: /AI assistant/ }))
    fireEvent.change(screen.getByLabelText('Message the AI assistant'), { target: { value: 'swap 106b for 107' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    const card = await screen.findByRole('region', { name: 'Proposed changes for Autumn' })
    expect(within(card).getByText(/Lecture 01 · Mon Wed Fri 11:30 AM–12:20 PM/)).toBeInTheDocument()
    expect(within(card).getByText(/Lecture 01 · Tue Thu 1:30 PM–2:50 PM/)).toBeInTheDocument()
    expect(within(card).getByText(/Autumn total after this change: 3–5 units/)).toBeInTheDocument()
    expect(within(card).queryByText(/conflict/i)).not.toBeInTheDocument() // not asked to fit, so not mentioned
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(within(calendar).queryByText('CS 107')).not.toBeInTheDocument() // not yet

    fireEvent.click(within(card).getByRole('button', { name: 'Apply' }))
    expect(within(card).getByText('✓ Applied to your calendar')).toBeInTheDocument()
    expect(within(calendar).getAllByText('CS 107').length).toBeGreaterThan(0)
    expect(within(calendar).queryByText('CS 106B')).not.toBeInTheDocument()
  })

  it('a proposal checked for fit says it adds no conflicts', async () => {
    mockApi({ '/api/chat': { ...CHAT_PROPOSAL, proposal: { ...CHAT_PROPOSAL.proposal, checked: true } } })
    window.location.hash = '#assistant'
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Add CS 106B to my autumn schedule' }))
    const card = await screen.findByRole('region', { name: 'Proposed changes for Autumn' })
    expect(within(card).getByText(/Adds no conflicts with your other classes or busy times/)).toBeInTheDocument()
  })

  it('Dismiss leaves the calendar alone', async () => {
    mockApi({ '/api/chat': CHAT_PROPOSAL })
    window.location.hash = '#assistant'
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Add CS 106B to my autumn schedule' }))
    const card = await screen.findByRole('region', { name: 'Proposed changes for Autumn' })
    fireEvent.click(within(card).getByRole('button', { name: 'Dismiss' }))
    expect(within(card).getByText('Dismissed. Nothing changed.')).toBeInTheDocument()
    expect(screen.getByText(/Nothing planned for Autumn yet/)).toBeInTheDocument()
  })

  it('"See all in Browse" opens Browse with the same filters', async () => {
    const fetch = mockApi({ '/api/chat': CHAT_SEARCH }, 200, 45)
    window.location.hash = '#assistant'
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Intro psych classes with no prerequisites' }))
    fireEvent.click(await screen.findByRole('button', { name: 'See all 45 in Browse →' }))

    expect(screen.getByText('Browse courses', { selector: 'h1' })).toBeVisible()
    await waitFor(() =>
      expect(lastSent<SearchRequest>(fetch, '/api/courses/search').filters).toEqual({
        subjects: ['CS'],
        no_prerequisites: true,
        max_course_number: 99,
      }),
    )
    expect(screen.getByRole('button', { name: 'No prerequisites' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Intro (under 100)' })).toHaveAttribute('aria-pressed', 'true')
  })

  it("shows the server's explanation when the AI is unavailable", async () => {
    mockApi({ '/api/chat': { detail: 'The AI assistant is unavailable right now. Try again shortly.' } }, 503)
    window.location.hash = '#assistant'
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Intro psych classes with no prerequisites' }))
    expect(await screen.findByText('The AI assistant is unavailable right now. Try again shortly.')).toBeInTheDocument()
  })
})

// Google's sign-in script, faked: its button "signs in" with a made-up ID token.
function stubGoogle() {
  let callback: ((response: { credential: string }) => void) | undefined
  const id = {
    initialize: vi.fn((config: { callback: typeof callback }) => {
      callback = config.callback
    }),
    renderButton: vi.fn((parent: HTMLElement) => {
      const button = document.createElement('button')
      button.textContent = 'Sign in with Google'
      button.onclick = () => callback?.({ credential: 'google-id-token' })
      parent.replaceChildren(button)
    }),
  }
  vi.stubGlobal('google', { accounts: { id } })
  return id
}

describe('Sign-in', () => {
  beforeEach(() => {
    localStorage.removeItem('redwoodsearch.session.v1')
  })

  it('signed out, every page is the landing page with Google sign-in', async () => {
    const google = stubGoogle()
    mockApi({})
    window.location.hash = '#browse'
    render(<App />)
    expect(screen.getByRole('region', { name: 'Welcome' })).toBeVisible()
    expect(await screen.findByRole('button', { name: 'Sign in with Google' })).toBeVisible()
    expect(google.initialize).toHaveBeenCalledWith(expect.objectContaining({ client_id: 'test-client-id', hd: 'stanford.edu' }))
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Weekly calendar', hidden: true })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Browse courses' })).not.toBeInTheDocument()
  })

  it('signing in opens Browse, and every request carries the session key', async () => {
    stubGoogle()
    const fetch = mockApi({ '/api/auth/google': SESSION })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Sign in with Google' }))

    expect(await screen.findByText('Programming Abstractions')).toBeVisible()
    expect(window.location.hash).toBe('#browse')
    expect(lastSent(fetch, '/api/auth/google')).toEqual({ credential: 'google-id-token' })
    const search = fetch.mock.calls.find(([p]) => p === '/api/courses/search')
    expect(new Headers(search?.[1]?.headers).get('Authorization')).toBe('Bearer session-key')
    expect(screen.getByText('Sam')).toBeInTheDocument() // first name in the nav bar
  })

  it("explains why an account that isn't stanford.edu was refused", async () => {
    stubGoogle()
    const detail = 'RedwoodSearch is for Stanford students: use your stanford.edu account.'
    mockApi({ '/api/auth/google': { detail } }, 403)
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Sign in with Google' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(detail)
    expect(screen.getByRole('region', { name: 'Welcome' })).toBeVisible()
  })

  it('an expired session goes back to the landing page', async () => {
    stubGoogle()
    localStorage.setItem('redwoodsearch.session.v1', JSON.stringify(SESSION))
    vi.stubGlobal(
      'fetch',
      vi.fn((path: string) =>
        Promise.resolve(
          path === '/api/auth/config'
            ? new Response(JSON.stringify({ google_client_id: 'test-client-id' }))
            : new Response(JSON.stringify({ detail: 'Not signed in.' }), { status: 401 }),
        ),
      ),
    )
    render(<App />)
    expect(await screen.findByRole('region', { name: 'Welcome' })).toBeVisible()
    expect(localStorage.getItem('redwoodsearch.session.v1')).toBeNull()
  })

  it('Sign out ends the session and returns to the landing page', async () => {
    stubGoogle()
    localStorage.setItem('redwoodsearch.session.v1', JSON.stringify(SESSION))
    const fetch = mockApi({})
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('button', { name: 'Sign in with Google' })).toBeVisible()
    expect(fetch.mock.calls.some(([p]) => p === '/api/auth/signout')).toBe(true)
    expect(localStorage.getItem('redwoodsearch.session.v1')).toBeNull()
  })
})

describe('Saved calendar', () => {
  const CS106B = CHAT_PROPOSAL.proposal.remove[0]
  const CS107 = CHAT_PROPOSAL.proposal.add[0]

  it("loads the account's calendar and merges in what this browser had saved", async () => {
    localStorage.setItem('redwoodsearch.plan.v1', JSON.stringify([CS106B]))
    const fetch = mockApi({ '/api/plan': { quarter: 'Autumn', sections: [CS107], busy_times: [GYM], cart: [] } })
    render(<App />)
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(await within(calendar).findAllByText('CS 107')).not.toHaveLength(0)
    expect(within(calendar).getAllByText('CS 106B')).not.toHaveLength(0)
    expect(within(calendar).getAllByText('Gym')).not.toHaveLength(0)

    await waitFor(() => expect(savedPlans(fetch)).toHaveLength(1), { timeout: 2000 })
    expect(savedPlans(fetch)[0]).toEqual({
      quarter: 'Autumn',
      sections: [
        { term: '2026-2027 Autumn', class_id: 7 },
        { term: '2026-2027 Autumn', class_id: 1 },
      ],
      busy_times: [GYM],
      cart: [],
    })
    expect(localStorage.getItem('redwoodsearch.plan.v1')).toBeNull() // now only in the account
  })

  it('downloads the week as a calendar file, and opens Google Calendar to import it', async () => {
    mockApi({ '/api/plan': { quarter: 'Autumn', sections: [CS107], busy_times: [], cart: [] } })
    const files: Blob[] = []
    vi.stubGlobal('URL', { ...URL, createObjectURL: (blob: Blob) => (files.push(blob), 'blob:x'), revokeObjectURL: () => {} })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const open = vi.spyOn(window, 'open').mockImplementation(() => null)
    render(<App />)
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })

    fireEvent.click(await within(calendar).findByRole('button', { name: /Download \.ics/ }))
    expect(click).toHaveBeenCalledTimes(1)
    expect((click.mock.contexts[0] as HTMLAnchorElement).download).toBe('stanford-classes-2026-2027-autumn.ics')
    const ics = await files[0].text()
    expect(ics).toContain('SUMMARY:CS 107 Lecture')
    expect(ics).toContain('RRULE:FREQ=WEEKLY;BYDAY=TU,TH;')

    fireEvent.click(within(calendar).getByRole('button', { name: '📅 Add to Google Calendar' }))
    expect(files).toHaveLength(2)
    expect(open).toHaveBeenCalledWith('https://calendar.google.com/calendar/r/settings/export', '_blank', 'noopener')
    expect(within(calendar).getByRole('status')).toHaveTextContent('press Import')
    click.mockRestore()
    open.mockRestore()
  })

  it("doesn't save when nothing changed", async () => {
    const fetch = mockApi({ '/api/plan': { quarter: 'Autumn', sections: [CS107], busy_times: [], cart: [] } })
    render(<App />)
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    expect(await within(calendar).findAllByText('CS 107')).not.toHaveLength(0)
    await new Promise((resolve) => setTimeout(resolve, 1000))
    expect(savedPlans(fetch)).toEqual([])
  })
})

describe('Shopping cart', () => {
  // The signed-in student's saved plan with CS 106B already in the cart.
  const IN_CART = { '/api/plan': { ...EMPTY_PLAN, cart: [COURSES[0]] }, '/api/courses/CS/106B': DETAIL }

  // A matchMedia that says the screen is wide enough for the cart beside the calendar.
  function wideScreen() {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: true,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    }))
  }

  it('adds a course from its details and removes it again', async () => {
    const fetch = mockApi({ '/api/courses/CS/106B': DETAIL })
    render(<App />)
    const cart = screen.getByRole('region', { name: 'Shopping cart' })
    expect(within(cart).getByText(/Shopping around\?/)).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /Programming Abstractions/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add CS 106B to cart' }))
    expect(within(cart).getByText('CS 106B')).toBeInTheDocument()
    expect(within(cart).getByText('Programming Abstractions')).toBeInTheDocument()
    await waitFor(() => expect(savedPlans(fetch).at(-1)?.cart).toEqual([{ subject: 'CS', code: '106B' }]), {
      timeout: 2000,
    }) // saved to the account, as names only

    fireEvent.click(within(screen.getByRole('main')).getByRole('button', { name: 'Remove CS 106B from cart' }))
    expect(within(cart).queryByText('CS 106B')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add CS 106B to cart' })).toBeInTheDocument()
  })

  it('puts a course with one choice on the calendar with +, and takes it off again', async () => {
    mockApi(IN_CART)
    render(<App />)
    const cart = screen.getByRole('region', { name: 'Shopping cart' })
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })

    fireEvent.click(await within(cart).findByRole('button', { name: 'Add CS 106B to calendar' }))
    // The only lecture goes straight on (Mon, Wed, Fri, plus the list entry); the course stays in the cart.
    await waitFor(() => expect(within(calendar).getAllByText('CS 106B')).toHaveLength(4))
    expect(within(cart).getByText('CS 106B')).toBeInTheDocument()

    fireEvent.click(within(cart).getByRole('button', { name: 'Take CS 106B off the calendar' }))
    expect(within(calendar).queryByText('CS 106B')).not.toBeInTheDocument()
    expect(within(cart).getByRole('button', { name: 'Add CS 106B to calendar' })).toBeInTheDocument()
  })

  it('puts a course dropped on the calendar on it', async () => {
    mockApi(IN_CART)
    render(<App />)
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    const handle = await screen.findByTitle('Drag onto your week')

    const dataTransfer = {
      types: ['application/x-redwoodsearch-course'],
      getData: () => 'CS 106B',
      setData: vi.fn(),
      setDragImage: vi.fn(),
    }
    fireEvent.dragStart(handle, { dataTransfer })
    expect(dataTransfer.setData).toHaveBeenCalledWith('application/x-redwoodsearch-course', 'CS 106B')
    fireEvent.dragOver(calendar, { dataTransfer })
    expect(within(calendar).getByText('Drop to try it on your week')).toBeInTheDocument()
    fireEvent.drop(calendar, { dataTransfer })

    expect(within(calendar).queryByText('Drop to try it on your week')).not.toBeInTheDocument()
    await waitFor(() => expect(within(calendar).getAllByText('CS 106B')).toHaveLength(4))
  })

  it('removes a course swiped left, with Undo', async () => {
    const fetch = mockApi(IN_CART)
    render(<App />)
    const cart = screen.getByRole('region', { name: 'Shopping cart' })
    const card = await within(cart).findByText('Programming Abstractions')

    // A short swipe springs back.
    fireEvent.pointerDown(card, { button: 0, clientX: 300, clientY: 100 })
    fireEvent.pointerMove(card, { clientX: 260, clientY: 102 })
    fireEvent.pointerUp(card)
    expect(within(cart).getByText('Programming Abstractions')).toBeInTheDocument()
    expect(within(cart).getByRole('button', { name: /Programming Abstractions/ })).toHaveAttribute('aria-expanded', 'false') // not a click

    fireEvent.pointerDown(card, { button: 0, clientX: 300, clientY: 100 })
    fireEvent.pointerMove(card, { clientX: 250, clientY: 100 })
    fireEvent.pointerMove(card, { clientX: 150, clientY: 104 })
    fireEvent.pointerUp(card)
    await waitFor(() => expect(within(cart).queryByText('Programming Abstractions')).not.toBeInTheDocument())
    expect(within(cart).getByRole('status')).toHaveTextContent('Removed CS 106B from your cart.')
    await waitFor(() => expect(savedPlans(fetch).at(-1)?.cart).toEqual([]), { timeout: 2000 })

    fireEvent.click(within(cart).getByRole('button', { name: 'Undo' }))
    expect(within(cart).getByText('Programming Abstractions')).toBeInTheDocument()
    expect(within(cart).queryByRole('status')).not.toBeInTheDocument()
  })

  it('removes a course with the keyboard', async () => {
    mockApi(IN_CART)
    render(<App />)
    const cart = screen.getByRole('region', { name: 'Shopping cart' })
    fireEvent.click(await within(cart).findByRole('button', { name: 'Remove CS 106B from cart' }))
    await waitFor(() => expect(within(cart).queryByText('Programming Abstractions')).not.toBeInTheDocument())
  })

  it('opens the section picker when there is a choice to make', async () => {
    const lecture = DETAIL.terms[0].sections[0]
    const twoLectures = {
      ...DETAIL,
      terms: [{ ...DETAIL.terms[0], sections: [lecture, { ...lecture, class_id: 3, section_number: '02' }] }],
    }
    mockApi({ ...IN_CART, '/api/courses/CS/106B': twoLectures })
    render(<App />)
    const cart = screen.getByRole('region', { name: 'Shopping cart' })

    fireEvent.click(await within(cart).findByRole('button', { name: 'Add CS 106B to calendar' }))
    expect(await within(cart).findByText('Pick a section of each kind for Autumn:')).toBeInTheDocument()
    expect(screen.queryByText('1 section')).not.toBeInTheDocument() // nothing added yet

    fireEvent.click(within(cart).getByRole('button', { name: 'Add CS 106B Lecture 02 to calendar' }))
    expect(screen.getByText('1 section')).toBeInTheDocument()
    expect(within(cart).getByRole('button', { name: 'Take CS 106B off the calendar' })).toBeInTheDocument()
  })

  it('offers the quarters a course is offered in when it is not offered in the one on screen', async () => {
    mockApi(IN_CART)
    render(<App />)
    fireEvent.click(screen.getByRole('tab', { name: /Winter/ }))
    const cart = screen.getByRole('region', { name: 'Shopping cart' })

    fireEvent.click(await within(cart).findByRole('button', { name: 'Add CS 106B to calendar' }))
    expect(await within(cart).findByText('Not offered in Winter. Try it in:')).toBeInTheDocument()
    fireEvent.click(within(cart).getByRole('button', { name: 'Autumn' }))

    expect(screen.getByRole('tab', { name: /Autumn/ })).toHaveAttribute('aria-selected', 'true')
    await waitFor(() => expect(screen.getByText('1 section')).toBeInTheDocument())
  })

  it('opens beside the calendar on a wide screen', async () => {
    wideScreen()
    mockApi(IN_CART)
    render(<App />)
    const calendar = screen.getByRole('region', { name: 'Weekly calendar' })
    const inSameColumn = () =>
      calendar.parentElement?.contains(screen.getByRole('region', { name: 'Shopping cart' })) ?? false
    expect(inSameColumn()).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: /Open side-by-side/ }))
    expect(inSameColumn()).toBe(false)
    expect(localStorage.getItem('redwoodsearch.cartSideBySide')).toBe('on')

    fireEvent.click(screen.getByRole('button', { name: /Back under calendar/ }))
    expect(inSameColumn()).toBe(true)
  })

  it('offers side-by-side only on a wide screen', () => {
    mockApi(IN_CART)
    render(<App />)
    expect(screen.queryByRole('button', { name: /Open side-by-side/ })).not.toBeInTheDocument()
  })
})

describe('Profile', () => {
  const CONTACTS = {
    name: 'Psychology',
    website: 'https://psychology.stanford.edu/',
    address: 'Department of Psychology\n450 Jane Stanford Way',
    phone: '(650) 725-2400',
    emails: [{ label: 'Inquiries', email: 'psych-info@lists.stanford.edu' }],
    directories: [{ label: 'Administrative Staff', url: 'https://psychology.stanford.edu/people/administrative-staff' }],
    source_url: 'https://bulletin.stanford.edu/programs/undergraduate/psychology/contact-us',
  }
  const PSYCH = { slug: 'psychology--bachelor-of-arts', name: 'Psychology', degree: 'BA', url: 'https://x', contacts: CONTACTS }
  const EMPTY = {
    major: null, track: '', honors: null, graduation: null, found_contacts: null,
  } // fmt: skip
  const SAVED = { ...EMPTY, major: PSYCH }
  const PERSON = {
    name: 'Pat Doe',
    role: 'Student Services Officer',
    email: 'pdoe@stanford.edu',
    source_url: 'https://psychology.stanford.edu/people/administrative-staff',
  }

  beforeEach(() => {
    window.location.hash = '#profile'
  })

  function savedProfiles(fetch: ReturnType<typeof mockApi>): Record<string, unknown>[] {
    return fetch.mock.calls
      .filter(([p, init]) => p === '/api/profile' && init?.method === 'PUT')
      .map(([, init]) => JSON.parse(String(init?.body)))
  }

  it('shows the department contacts as soon as a major is picked, and saves it', async () => {
    const fetch = mockApi({ '/api/majors': [PSYCH], '/api/profile': EMPTY })
    render(<App />)
    expect(screen.getByRole('tab', { name: 'My profile' })).toHaveAttribute('aria-selected', 'true')
    const contacts = await screen.findByRole('region', { name: 'Who to contact' })
    expect(within(contacts).getByText(/Pick your major above/)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Major'), { target: { value: PSYCH.slug } })
    expect(within(contacts).getByRole('link', { name: 'psych-info@lists.stanford.edu' })).toHaveAttribute(
      'href',
      'mailto:psych-info@lists.stanford.edu',
    )
    expect(within(contacts).getByRole('link', { name: '(650) 725-2400' })).toHaveAttribute('href', 'tel:6507252400')
    expect(within(contacts).getByRole('link', { name: 'Stanford Bulletin' })).toHaveAttribute('href', CONTACTS.source_url)
    await waitFor(() => expect(savedProfiles(fetch).at(-1)?.major).toBe(PSYCH.slug), { timeout: 2000 })
  })

  it('saves honors and the graduation quarter', async () => {
    const fetch = mockApi({ '/api/majors': [PSYCH], '/api/profile': SAVED })
    render(<App />)
    fireEvent.click(await screen.findByRole('radio', { name: 'Honors' }))
    fireEvent.change(screen.getByLabelText('Graduation quarter'), { target: { value: 'Spring' } })
    fireEvent.change(screen.getByLabelText('Graduation year'), { target: { value: '2029' } })
    await waitFor(
      () =>
        expect(savedProfiles(fetch).at(-1)).toMatchObject({
          major: PSYCH.slug,
          honors: true,
          graduation: 'Spring 2029',
        }),
      { timeout: 2000 },
    )
  })

  it('finds named contacts on request', async () => {
    const fetch = mockApi({
      '/api/majors': [PSYCH],
      '/api/profile': SAVED,
      '/api/profile/find-contacts': { ...SAVED, found_contacts: [PERSON] },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: '✨ Find a named contact' }))
    expect(await screen.findByText('Pat Doe')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'pdoe@stanford.edu' })).toHaveAttribute('href', 'mailto:pdoe@stanford.edu')
    expect(screen.getByText(/double-check before you email/)).toBeInTheDocument()
    expect(fetch.mock.calls.some(([p, init]) => p === '/api/profile/find-contacts' && init?.method === 'POST')).toBe(true)
  })

  it('says so when no named contacts turned up', async () => {
    mockApi({ '/api/majors': [PSYCH], '/api/profile': { ...SAVED, found_contacts: [] } })
    render(<App />)
    expect(await screen.findByText(/No named contacts turned up/)).toBeInTheDocument()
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
