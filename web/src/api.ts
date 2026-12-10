// Mirrors api/models.py on the server; keep the two in sync.
export type CourseSummary = {
  subject: string
  code: string
  title: string
  units_min: number
  units_max: number
  gers: string[]
  terms: string[]
  career: string | null
  also_listed_as?: string[] // other names for the same course (cross-listings), e.g. ["CSRE 372"]
}

export type PrereqStatus = 'none' | 'recommended' | 'consent' | 'required'
export type Timing = 'scheduled' | 'arranged' | 'tba'

export type Instructor = { sunet: string; name: string; role: string | null }

export type Meeting = {
  days: string[]
  start_minute: number | null
  end_minute: number | null
  start_date: string | null
  end_date: string | null
  location: string | null
  instructors: Instructor[]
}

export type Section = {
  class_id: number
  section_number: string
  component: string
  units_min: number
  units_max: number
  timing: Timing
  instruction_mode: string | null
  enroll_status: string | null
  num_enrolled: number | null
  max_enrolled: number | null
  num_waitlist: number | null
  max_waitlist: number | null
  notes: string | null
  meetings: Meeting[]
}

export type TermSections = { term: string; quarter: string; sections: Section[] }

export type CourseDetail = {
  subject: string
  code: string
  title: string
  description: string
  units_min: number
  units_max: number
  gers: string[]
  grading: string | null
  career: string | null
  final_exam: string | null
  remote: boolean | null
  repeatable: boolean | null
  prereq: { status: PrereqStatus; text: string | null; courses: string[] }
  cross_listings: string[]
  terms: TermSections[]
}

// A weekly time the student isn't available, e.g. "Gym", Mon Wed 5–6 PM.
export type BusyTime = {
  id: string
  label: string
  days: string[]
  start_minute: number
  end_minute: number
}

export type ScheduleCheck = {
  valid: boolean
  conflicts: {
    section: string // section key "<term>:<class_id>"
    other: string // another section key, or a busy time id
    other_is_busy: boolean
    days: string[]
    start_minute: number
    end_minute: number
  }[]
  warnings: { kind: 'same_course' | 'same_component'; sections: string[] }[]
  unchecked: string[]
  units_min: number
  units_max: number
}

// --- signing in ----------------------------------------------------------------------------------

export type Me = { email: string; name: string; picture_url: string | null }
export type Session = { token: string; user: Me }

const SESSION_KEY = 'redwoodsearch.session.v1'

// The session key from signing in, sent on every request. Kept in this browser until sign-out.
export function storedSession(): Session | null {
  try {
    const saved = JSON.parse(localStorage.getItem(SESSION_KEY) ?? 'null')
    return typeof saved?.token === 'string' ? saved : null
  } catch {
    return null
  }
}

export function storeSession(session: Session | null) {
  try {
    if (session) localStorage.setItem(SESSION_KEY, JSON.stringify(session))
    else localStorage.removeItem(SESSION_KEY)
  } catch {
    // Storage unavailable (private browsing): the student stays signed in until the page closes.
  }
}

const signedOutListeners = new Set<() => void>()

// Called when the server says the session is gone (expired or signed out elsewhere).
export function onSignedOut(listener: () => void): () => void {
  signedOutListeners.add(listener)
  return () => signedOutListeners.delete(listener)
}

async function getJson<T>(path: string, what: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  const token = storedSession()?.token
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(path, { ...init, headers })
  if (response.status === 401 && token) {
    storeSession(null)
    for (const listener of signedOutListeners) listener()
  }
  if (!response.ok) {
    // Prefer the server's own explanation (e.g. "AI search is unavailable right now") when it sends one.
    const detail = await response
      .json()
      .then((body) => (typeof body?.detail === 'string' ? body.detail : null))
      .catch(() => null)
    throw new Error(detail ?? `Failed to load ${what} (HTTP ${response.status})`)
  }
  return response.json()
}

// The server looks up each section's real meeting times; only identities are sent.
export function checkSchedule(
  sections: { term: string; class_id: number }[],
  busyTimes: BusyTime[],
  signal?: AbortSignal,
): Promise<ScheduleCheck> {
  return getJson('/api/schedule/check', 'conflict check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ sections, busy_times: busyTimes }),
    signal,
  })
}

// Mirrors api/models.py SearchFilters. Every field is optional.
export type SearchFilters = {
  query?: string
  subjects?: string[]
  quarters?: string[]
  units_min?: number
  units_max?: number
  gers?: string[]
  no_prerequisites?: boolean
  max_course_number?: number
  min_course_number?: number
  careers?: string[]
  days_off?: string[]
  start_after?: number // minutes since midnight
  end_before?: number
}

export type SearchResults = { total: number; page: number; page_size: number; courses: CourseSummary[] }

export function searchCourses(
  filters: SearchFilters,
  page: number,
  pageSize: number,
  signal?: AbortSignal,
): Promise<SearchResults> {
  return getJson('/api/courses/search', 'courses', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filters, page, page_size: pageSize }),
    signal,
  })
}

export function fetchSubjects(): Promise<string[]> {
  return getJson('/api/subjects', 'departments')
}

export function fetchCourse(subject: string, code: string): Promise<CourseDetail> {
  const path = `/api/courses/${encodeURIComponent(subject)}/${encodeURIComponent(code)}`
  return getJson(path, `${subject} ${code}`)
}

export type SuggestOption = {
  sections: string[] // section keys "<term>:<class_id>", one per kind of section
  unchecked: boolean // part of it has no published time yet
  early_meetings: number
  late_meetings: number
  new_days: number
}

// Ranked ways to take one course in one term that fit around the plan and busy times. Conflicts are
// decided by the server's checker; only section identities are sent.
export function suggestSchedule(
  request: {
    subject: string
    code: string
    term: string
    sections: { term: string; class_id: number }[]
    busy_times: BusyTime[]
    k?: number
  },
  signal?: AbortSignal,
): Promise<{ options: SuggestOption[] }> {
  return getJson('/api/schedule/suggest', 'suggestions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
    signal,
  })
}

export type AISearchResult = { question: string; filters: SearchFilters; results: SearchResults }

// Plain-English search: the server has Claude turn the question into filters, then runs the normal
// search with them. Course data in the result comes from the database, never from the AI.
export type ProposedSection = {
  key: string // "<term>:<class_id>"
  subject: string
  code: string
  title: string
  term: string
  quarter: string
  section: Section
}

// A calendar change the assistant suggested. It only takes effect when the student clicks Apply.
// `checked` is true when the student asked for it to fit and the server's checker found no new
// conflicts; otherwise conflicts weren't looked at (the student may still be shopping).
export type Proposal = {
  term: string
  quarter: string
  add: ProposedSection[]
  remove: ProposedSection[]
  units_min: number
  units_max: number
  checked: boolean
  notes: string[]
}

export type ChatReply = { reply: string; search: AISearchResult | null; proposal: Proposal | null }

export type ChatTurn = { role: 'student' | 'assistant'; text: string }

// The assistant: searches and proposes calendar changes. The plan and busy times are sent as
// section identities only; the server looks up real times itself.
export function chat(
  request: {
    message: string
    quarter: string
    plan: { term: string; class_id: number }[]
    busy_times: BusyTime[]
    history: ChatTurn[]
  },
  signal?: AbortSignal,
): Promise<ChatReply> {
  return getJson('/api/chat', 'the assistant', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
    signal,
  })
}

export function fetchAuthConfig(): Promise<{ google_client_id: string }> {
  return getJson('/api/auth/config', 'sign-in settings')
}

// Trade the ID token from Google's button for our own session key, and remember it.
export async function signInWithGoogle(credential: string): Promise<Session> {
  const session = await getJson<Session>('/api/auth/google', 'sign-in', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ credential }),
  })
  storeSession(session)
  return session
}

export function fetchMe(): Promise<Me> {
  return getJson('/api/me', 'your account')
}

export async function signOut(): Promise<void> {
  try {
    await fetch('/api/auth/signout', {
      method: 'POST',
      headers: { Authorization: `Bearer ${storedSession()?.token ?? ''}` },
    })
  } catch {
    // Offline: the key is still forgotten here, and it expires on the server by itself.
  }
  storeSession(null)
}

// --- the saved calendar --------------------------------------------------------------------------

export type SavedPlanIn = {
  quarter: string
  sections: { term: string; class_id: number }[]
  busy_times: BusyTime[]
  cart: { subject: string; code: string }[]
}
// Sections and cart courses come back with full details, fresh from the catalog.
export type SavedPlan = { quarter: string; sections: ProposedSection[]; busy_times: BusyTime[]; cart: CourseSummary[] }

export function fetchPlan(): Promise<SavedPlan> {
  return getJson('/api/plan', 'your saved calendar')
}

// `keepalive` lets the save finish while the page is closing.
export function savePlan(plan: SavedPlanIn, keepalive = false): Promise<SavedPlan> {
  return getJson('/api/plan', 'your calendar', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(plan),
    keepalive,
  })
}

// --- the Profile tab (mirrors api/models.py) ---

export type DepartmentContacts = {
  name: string
  website: string | null
  address: string | null // lines separated by newlines
  phone: string | null
  emails: { label: string; email: string }[]
  directories: { label: string; url: string }[]
  source_url: string // its Stanford Bulletin "Contact Us" page
}

export type Major = { slug: string; name: string; degree: 'BA' | 'BS'; url: string; contacts: DepartmentContacts }

// A named contact Claude found on a stanford.edu page; the server checked the page shows both.
export type FoundContact = { name: string; role: string; email: string; source_url: string }

export type ProfileIn = {
  major: string | null // a Major slug
  track: string
  honors: boolean | null
  graduation: string | null // "Spring 2028"
}

export type Profile = Omit<ProfileIn, 'major'> & { major: Major | null; found_contacts: FoundContact[] | null }

export function fetchMajors(): Promise<Major[]> {
  return getJson('/api/majors', 'majors')
}

export function fetchProfile(): Promise<Profile> {
  return getJson('/api/profile', 'your profile')
}

export function saveProfile(profile: ProfileIn): Promise<Profile> {
  return getJson('/api/profile', 'your profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(profile),
  })
}

export function findContacts(): Promise<Profile> {
  return getJson('/api/profile/find-contacts', 'contacts', { method: 'POST' })
}
