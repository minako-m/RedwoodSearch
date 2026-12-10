import { type FormEvent, useRef, useState } from 'react'
import { type AISearchResult, type ChatReply, type ChatTurn, chat, type SearchFilters } from './api.ts'
import { CourseList } from './CourseList.tsx'
import { filterLabels } from './filterLabels.ts'
import { Logo } from './Logo.tsx'
import { usePlan } from './plan.ts'
import { ProposalCard } from './Proposal.tsx'
import { Redwood, Treeline } from './Redwoods.tsx'
import { ReplyText } from './ReplyText.tsx'

type Message =
  | { from: 'student'; text: string }
  | { from: 'assistant'; text: string }
  | { from: 'assistant'; pending: true }
  | { from: 'assistant'; reply: ChatReply }

const WELCOME: Message = {
  from: 'assistant',
  text:
    'Hi! Tell me what you’re looking for, like "a 3–4 unit class on cognition that leaves Fridays free," ' +
    'and I’ll find real classes from the 2026–27 catalog. I can also change your calendar: try "add CS 106B to my ' +
    'autumn schedule." You review every change before it’s applied.',
}

const HISTORY_TURNS = 10 // earlier messages sent along (the server accepts up to 10)

const EXAMPLES = [
  'Intro psych classes with no prerequisites',
  'A WAYS-SI class on Tuesdays and Thursdays',
  'Add CS 106B to my autumn schedule',
]

export function Assistant({ onOpenInBrowse }: { onOpenInBrowse: (filters: SearchFilters) => void }) {
  const plan = usePlan()
  const [messages, setMessages] = useState<Message[]>([WELCOME])
  const [draft, setDraft] = useState('')
  const busy = messages.some((m) => 'pending' in m)
  const bottom = useRef<HTMLLIElement>(null)

  async function send(text: string) {
    const question = text.trim()
    if (!question || busy) return
    setMessages((current) => [...current, { from: 'student', text: question }, { from: 'assistant', pending: true }])
    setDraft('')
    // Earlier messages as plain text, so follow-ups ("only CS ones", "add the first one") make sense.
    const history: ChatTurn[] = messages
      .slice(1) // not the welcome message
      .flatMap((m): ChatTurn[] =>
        m.from === 'student' ? [{ role: 'student', text: m.text }] : 'reply' in m ? [{ role: 'assistant', text: m.reply.reply }] : [],
      )
      .slice(-HISTORY_TURNS)
    let reply: Message
    try {
      const answer = await chat({
        message: question,
        quarter: plan.quarter,
        plan: plan.planned.map((p) => ({ term: p.term, class_id: p.section.class_id })),
        busy_times: plan.busy,
        history,
      })
      reply = { from: 'assistant', reply: answer }
    } catch (error) {
      reply = { from: 'assistant', text: (error as Error).message }
    }
    setMessages((current) => [...current.filter((m) => !('pending' in m)), reply])
    bottom.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' })
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void send(draft)
  }

  return (
    <section
      aria-label="AI assistant"
      className="flex min-h-[32rem] flex-col overflow-hidden rounded-3xl border border-bark-100 bg-white shadow-sm"
    >
      {/* A pale forest edge along the top of the chat. */}
      <Treeline color="var(--color-redwood-100)" className="px-4 pt-2" />
      <ul className="flex-1 space-y-4 p-5">
        {messages.map((message, i) =>
          message.from === 'student' ? (
            <li key={i} className="animate-enter flex justify-end">
              <p className="max-w-[80%] rounded-2xl rounded-tr-sm bg-bark-100 px-4 py-2 text-bark-900">{message.text}</p>
            </li>
          ) : (
            <li key={i} className="animate-enter flex items-start gap-2">
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-redwood-700">
                <Logo variant="white" decorative className="size-6" />
              </span>
              <div className="min-w-0 flex-1">
                {'pending' in message && (
                  <p className="inline-flex items-end gap-2 rounded-2xl rounded-tl-sm bg-redwood-50 px-4 py-2 text-redwood-700">
                    {/* Little trees hopping in turn while the assistant works. */}
                    <span aria-hidden="true" className="flex items-end gap-0.5">
                      {[0, 1, 2].map((i) => (
                        <span key={i} style={{ animation: `hop 1.1s ease-in-out ${i * 0.15}s infinite` }}>
                          <Redwood height={i === 1 ? 22 : 16} face={i === 1} sway={0} />
                        </span>
                      ))}
                    </span>
                    Thinking…
                  </p>
                )}
                {'text' in message && (
                  <p className="inline-block max-w-[90%] rounded-2xl rounded-tl-sm bg-redwood-50 px-4 py-2 text-redwood-900">
                    {message.text}
                  </p>
                )}
                {'reply' in message && (
                  <div className="space-y-3">
                    {message.reply.reply && (
                      <div className="inline-block max-w-[90%] rounded-2xl rounded-tl-sm bg-redwood-50 px-4 py-2 text-redwood-900">
                        <ReplyText text={message.reply.reply} />
                      </div>
                    )}
                    {message.reply.proposal && <ProposalCard proposal={message.reply.proposal} />}
                    {message.reply.search && <SearchReply result={message.reply.search} onOpenInBrowse={onOpenInBrowse} />}
                  </div>
                )}
              </div>
            </li>
          ),
        )}
        <li ref={bottom} aria-hidden="true" />
      </ul>

      {messages.length === 1 && (
        <div className="flex flex-wrap gap-2 px-5 pb-3">
          {EXAMPLES.map((example, i) => (
            <button
              key={example}
              type="button"
              onClick={() => void send(example)}
              style={{ animationDelay: `${200 + i * 80}ms` }}
              className="animate-enter cursor-pointer rounded-full border border-redwood-200 px-3 py-1 text-sm text-redwood-700 hover:bg-redwood-50"
            >
              {example}
            </button>
          ))}
        </div>
      )}

      {messages.length > 1 && (
        <div className="flex justify-end px-5 pb-2">
          <button
            type="button"
            onClick={() => setMessages([WELCOME])}
            disabled={busy}
            className="cursor-pointer text-xs text-bark-400 underline decoration-bark-200 underline-offset-2 hover:text-bark-700 disabled:opacity-40"
          >
            Start over
          </button>
        </div>
      )}

      <form onSubmit={onSubmit} className="flex gap-2 border-t border-bark-100 p-3">
        <label htmlFor="assistant-input" className="sr-only">
          Message the AI assistant
        </label>
        <input
          id="assistant-input"
          value={draft}
          maxLength={500}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Describe the classes you want…"
          className="min-w-0 flex-1 rounded-full border border-bark-200 bg-cream px-4 py-2 placeholder:text-bark-400 focus:border-redwood-400 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!draft.trim() || busy}
          className="cursor-pointer rounded-full bg-redwood-600 px-5 py-2 font-bold text-cream hover:bg-redwood-700 disabled:cursor-default disabled:opacity-40"
        >
          Send
        </button>
      </form>
    </section>
  )
}

// What the AI understood (as chips), how many courses match, and the first few as real course cards.
function SearchReply({
  result,
  onOpenInBrowse,
}: {
  result: AISearchResult
  onOpenInBrowse: (filters: SearchFilters) => void
}) {
  const labels = filterLabels(result.filters)
  const { total, courses } = result.results
  return (
    <div className="space-y-3" aria-label="Search results">
      <div className="rounded-2xl rounded-tl-sm bg-redwood-50 px-4 py-3 text-redwood-900">
        {labels.length > 0 ? (
          <>
            <p className="text-sm font-semibold">I searched for:</p>
            <ul aria-label="Filters" className="mt-2 flex flex-wrap gap-1.5">
              {labels.map((label) => (
                <li key={label} className="animate-pop rounded-full bg-white px-2.5 py-0.5 font-label text-sm font-semibold text-redwood-700">
                  {label}
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="text-sm">I didn’t find anything specific to search for, so here’s the whole catalog.</p>
        )}
        <p className="mt-2 text-sm">
          {total === 0
            ? 'No courses match. Try rephrasing, or loosen one of these.'
            : `${total.toLocaleString()} ${total === 1 ? 'course matches' : 'courses match'}${total > courses.length ? `; here are the first ${courses.length}` : ''}.`}
        </p>
      </div>
      {courses.length > 0 && <CourseList courses={courses} />}
      <button
        type="button"
        onClick={() => onOpenInBrowse(result.filters)}
        className="cursor-pointer rounded-full border border-redwood-300 bg-white px-4 py-1.5 text-sm font-bold text-redwood-700 hover:bg-redwood-50"
      >
        {total > courses.length ? `See all ${total.toLocaleString()} in Browse →` : 'Open in Browse to adjust →'}
      </button>
    </div>
  )
}
