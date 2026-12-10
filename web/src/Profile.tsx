import { type ReactNode, useEffect, useRef, useState } from 'react'
import {
  type DepartmentContacts,
  fetchMajors,
  fetchProfile,
  findContacts,
  type FoundContact,
  type Major,
  type Profile as Saved,
  type ProfileIn,
  saveProfile,
} from './api.ts'
import { QUARTER_EMOJI, QUARTERS } from './plan.ts'
import { Grove, Redwood } from './Redwoods.tsx'

const SAVE_DELAY_MS = 700 // wait for a pause in typing before saving
const FIRST_YEAR = 2026
const YEARS = Array.from({ length: 7 }, (_, i) => FIRST_YEAR + i)
// Where registration questions go when they aren't the department's (linked from the Bulletin).
const STUDENT_SERVICES = 'https://studentservices.stanford.edu/'

const INPUT =
  'mt-1 w-full rounded-full border border-bark-200 bg-cream px-4 py-2 placeholder:text-bark-300 focus:border-redwood-400 focus:outline-none'

function toForm(profile: Saved): ProfileIn {
  const { major, track, honors, graduation } = profile
  return { major: major?.slug ?? null, track, honors, graduation }
}

type Status = 'idle' | 'saving' | 'saved' | 'error'

// "My profile": the student's major, track, honors, and graduation quarter, saved to their account as
// they type. The AI assistant reads it too. Picking a major shows that department's
// contacts right away, from the Stanford Bulletin.
export function Profile() {
  const [majors, setMajors] = useState<Major[] | null>(null)
  const [saved, setSaved] = useState<Saved | null>(null)
  const [form, setForm] = useState<ProfileIn | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [status, setStatus] = useState<Status>('idle')
  const onServer = useRef('')

  useEffect(() => {
    Promise.all([fetchMajors(), fetchProfile()])
      .then(([majors, profile]) => {
        setMajors(majors)
        setSaved(profile)
        const initial = toForm(profile)
        onServer.current = JSON.stringify(initial)
        setForm(initial)
      })
      .catch((error: Error) => setLoadError(error.message))
  }, [])

  useEffect(() => {
    if (!form) return
    const body = JSON.stringify(form)
    if (body === onServer.current) return
    const timer = setTimeout(() => {
      setStatus('saving')
      saveProfile(form)
        .then((profile) => {
          onServer.current = body
          setSaved(profile)
          setStatus('saved')
        })
        .catch(() => setStatus('error'))
    }, SAVE_DELAY_MS)
    return () => clearTimeout(timer)
  }, [form])

  if (loadError) return <p className="rounded-2xl bg-bark-100 px-4 py-3 text-bark-800">{loadError}</p>
  if (!form || !majors || !saved)
    return (
      <div className="flex flex-col items-center gap-3 py-6 text-bark-500">
        <span aria-hidden="true" className="flex items-end gap-1">
          {[0, 1, 2].map((i) => (
            <span key={i} style={{ animation: `hop 1.1s ease-in-out ${i * 0.15}s infinite` }}>
              <Redwood height={i === 1 ? 48 : 34} face sway={0} />
            </span>
          ))}
        </span>
        <p>Loading your profile…</p>
      </div>
    )

  const set = (change: Partial<ProfileIn>) => setForm({ ...form, ...change })
  const major = majors.find((m) => m.slug === form.major) ?? null
  const [gradQuarter, gradYear] = form.graduation?.split(' ') ?? ['', '']
  const setGraduation = (quarter: string, year: string) =>
    set({ graduation: quarter && year ? `${quarter} ${year}` : null })

  return (
    <>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex items-end gap-3">
          <h1 className="font-display text-4xl font-black tracking-tight text-redwood-800">My profile</h1>
          <Grove
            className="mb-1"
            trees={[
              [24, 'var(--color-redwood-400)'],
              [40, 'var(--color-redwood-600)', true],
              [30, 'var(--color-redwood-500)', true],
            ]}
          />
        </div>
        <SaveStatus status={status} />
      </div>
      <p className="mb-4 text-sm text-bark-600">
        The <span className="font-semibold">✨ AI assistant</span> uses this when you ask about your major or graduating,
        and when you ask who to contact.
      </p>

      <section aria-label="About you" className="space-y-4 rounded-3xl border border-bark-100 bg-white p-5 shadow-sm">
        <Field label="Major">
          <select value={form.major ?? ''} onChange={(e) => set({ major: e.target.value || null })} className={INPUT}>
            <option value="">Pick your major</option>
            {majors.map((m) => (
              <option key={m.slug} value={m.slug}>
                {m.name} ({m.degree})
              </option>
            ))}
          </select>
        </Field>

        <Field label="Track or concentration" hint="Optional">
          <input
            value={form.track}
            onChange={(e) => set({ track: e.target.value })}
            maxLength={120}
            placeholder="e.g. Artificial Intelligence"
            className={INPUT}
          />
        </Field>

        <fieldset>
          <legend className="font-label text-sm font-bold text-bark-700">Honors</legend>
          <div role="radiogroup" aria-label="Honors" className="mt-1 inline-flex gap-1 rounded-full bg-bark-50 p-1">
            {(
              [
                [true, 'Honors'],
                [false, 'No honors'],
                [null, 'Not sure yet'],
              ] as const
            ).map(([value, label]) => (
              <button
                key={label}
                type="button"
                role="radio"
                aria-checked={form.honors === value}
                onClick={() => set({ honors: value })}
                className={`cursor-pointer rounded-full px-3 py-1 font-label text-xs font-bold transition ${
                  form.honors === value ? 'bg-redwood-600 text-cream shadow-sm' : 'text-bark-600 hover:bg-bark-100'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </fieldset>

        <fieldset>
          <legend className="font-label text-sm font-bold text-bark-700">Graduation quarter</legend>
          <div className="mt-1 flex gap-2">
            <select
              aria-label="Graduation quarter"
              value={gradQuarter}
              onChange={(e) => setGraduation(e.target.value, gradYear || String(FIRST_YEAR + 2))}
              className={`${INPUT} mt-0`}
            >
              <option value="">Quarter</option>
              {QUARTERS.map((q) => (
                <option key={q} value={q}>
                  {QUARTER_EMOJI[q]} {q}
                </option>
              ))}
            </select>
            <select
              aria-label="Graduation year"
              value={gradYear}
              onChange={(e) => setGraduation(gradQuarter || 'Spring', e.target.value)}
              className={`${INPUT} mt-0`}
            >
              <option value="">Year</option>
              {YEARS.map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </div>
        </fieldset>
      </section>

      <Contacts
        major={major}
        saved={saved}
        onFound={(profile) => setSaved(profile)}
      />
    </>
  )
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="font-label text-sm font-bold text-bark-700">{label}</span>
      {hint && <span className="ml-2 text-xs text-bark-400">{hint}</span>}
      {children}
    </label>
  )
}

function SaveStatus({ status }: { status: Status }) {
  if (status === 'idle') return null
  const text = { saving: 'Saving…', saved: 'Saved ✓', error: "Couldn't save. It'll try again on your next change." }[status]
  return (
    <span
      role="status"
      className={`animate-pop rounded-full px-3 py-1 font-label text-xs font-semibold ${
        status === 'error' ? 'bg-amber-50 text-amber-900' : 'bg-redwood-50 text-redwood-700'
      }`}
    >
      {text}
    </span>
  )
}

// "Who to contact": the department's contacts from the Bulletin, plus named people on request.
function Contacts({ major, saved, onFound }: { major: Major | null; saved: Saved; onFound: (profile: Saved) => void }) {
  const [finding, setFinding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Named contacts belong to the saved major; while a new major is still saving, there are none.
  const isSaved = major !== null && saved.major?.slug === major.slug
  const found = isSaved ? saved.found_contacts : null

  function find() {
    setFinding(true)
    setError(null)
    findContacts()
      .then(onFound)
      .catch((e: Error) => setError(e.message))
      .finally(() => setFinding(false))
  }

  return (
    <section aria-label="Who to contact" className="mt-6 rounded-3xl border border-bark-100 bg-white p-5 shadow-sm">
      <div className="flex items-end gap-2">
        <h2 className="font-display text-2xl font-black text-redwood-800">Who to contact</h2>
        <Grove
          className="mb-1"
          trees={[
            [26, 'var(--color-redwood-500)', true],
            [18, 'var(--color-redwood-300)'],
          ]}
        />
      </div>
      {!major ? (
        <p className="mt-2 text-sm text-bark-500">Pick your major above to see your department's contacts.</p>
      ) : (
        <div key={major.slug} className="animate-enter">
          <DepartmentCard contacts={major.contacts} />

          <div className="mt-4 border-t border-bark-100 pt-4">
            <h3 className="font-label text-sm font-bold text-bark-700">Named contacts</h3>
            {found === null ? (
              <>
                <p className="mt-1 text-sm text-bark-500">
                  The Bulletin doesn't name people. The AI can look on stanford.edu for your student services officer
                  and director of undergraduate studies.
                </p>
                <button
                  type="button"
                  onClick={find}
                  disabled={!isSaved || finding}
                  className="mt-2 cursor-pointer rounded-full border border-redwood-300 bg-white px-3 py-1 text-xs font-bold text-redwood-700 hover:bg-redwood-50 disabled:cursor-default disabled:opacity-50"
                >
                  {finding ? <span className="animate-pulse">Searching stanford.edu…</span> : '✨ Find a named contact'}
                </button>
              </>
            ) : found.length === 0 ? (
              <p className="mt-1 text-sm text-bark-500">
                No named contacts turned up on stanford.edu. The staff directory above lists everyone.
              </p>
            ) : (
              <>
                <ul className="mt-2 space-y-2">
                  {found.map((person) => (
                    <NamedContact key={person.email} person={person} />
                  ))}
                </ul>
                <p className="mt-2 text-xs text-bark-400">
                  Found by AI. Each name and email appeared on the linked stanford.edu page, but roles change: double-check
                  before you email.
                </p>
              </>
            )}
            {error && <p className="mt-2 text-sm text-bark-700">{error}</p>}
          </div>

          <p className="mt-4 border-t border-bark-100 pt-4 text-sm text-bark-600">
            University-wide registration questions:{' '}
            <a href={STUDENT_SERVICES} target="_blank" rel="noreferrer" className="font-semibold text-redwood-700 underline">
              Student Services Center
            </a>
          </p>
        </div>
      )}
    </section>
  )
}

function DepartmentCard({ contacts }: { contacts: DepartmentContacts }) {
  const link = 'font-semibold text-redwood-700 underline decoration-redwood-200 underline-offset-2 hover:text-redwood-900'
  return (
    <div className="mt-3 space-y-2 text-sm text-bark-700">
      <p className="font-display text-lg font-bold text-bark-900">
        {contacts.website ? (
          <a href={contacts.website} target="_blank" rel="noreferrer" className="hover:underline">
            {contacts.name} ↗
          </a>
        ) : (
          contacts.name
        )}
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
        {contacts.emails.map((e) => (
          <Row key={e.email} label={e.label || 'Email'}>
            <a href={`mailto:${e.email}`} className={link}>
              {e.email}
            </a>
          </Row>
        ))}
        {contacts.phone && (
          <Row label="Phone">
            <a href={`tel:${contacts.phone.replace(/[^\d+]/g, '')}`} className={link}>
              {contacts.phone}
            </a>
          </Row>
        )}
        {contacts.address && (
          <Row label="Office">
            <span className="whitespace-pre-line">{contacts.address}</span>
          </Row>
        )}
        {contacts.directories.length > 0 && (
          <Row label="Directories">
            <span className="flex flex-wrap gap-x-3 gap-y-1">
              {contacts.directories.map((d) => (
                <a key={d.url} href={d.url} target="_blank" rel="noreferrer" className={link}>
                  {d.label}
                </a>
              ))}
            </span>
          </Row>
        )}
      </dl>
      <p className="text-xs text-bark-400">
        From the{' '}
        <a href={contacts.source_url} target="_blank" rel="noreferrer" className="underline">
          Stanford Bulletin
        </a>
        .
      </p>
    </div>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="font-semibold text-bark-500">{label}</dt>
      <dd>{children}</dd>
    </>
  )
}

function NamedContact({ person }: { person: FoundContact }) {
  return (
    <li className="animate-enter rounded-2xl bg-bark-50 px-4 py-2 text-sm">
      <span className="font-bold text-bark-900">{person.name}</span>
      <span className="text-bark-500"> · {person.role}</span>
      <span className="block">
        <a href={`mailto:${person.email}`} className="font-semibold text-redwood-700 underline">
          {person.email}
        </a>
        <a href={person.source_url} target="_blank" rel="noreferrer" className="ml-2 text-xs text-bark-400 underline">
          source
        </a>
      </span>
    </li>
  )
}
