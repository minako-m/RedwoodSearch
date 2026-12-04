import { type FormEvent, useState } from 'react'
import { Logo } from './Logo.tsx'

type Message = { from: 'student' | 'assistant'; text: string }

const WELCOME: Message = {
  from: 'assistant',
  text:
    'Hi! Tell me about the quarter you want, like "a 3–4 unit class on cognition that leaves Fridays free," ' +
    'and I\'ll find real classes that fit your calendar.',
}

// Placeholder until the chat endpoint exists (Step 6): nothing is sent to a server or to Claude.
const NOT_CONNECTED =
  "I'm not connected yet, so I can't search for you. The AI assistant is coming soon! " +
  'For now, use Browse courses to find classes and add them to your week.'

const EXAMPLES = [
  'Intro psych classes with no prerequisites',
  'A WAYS-SI class on Tuesdays and Thursdays',
  'Something fun for 1–2 units in Winter',
]

export function Assistant() {
  const [messages, setMessages] = useState<Message[]>([WELCOME])
  const [draft, setDraft] = useState('')

  function send(text: string) {
    const trimmed = text.trim()
    if (!trimmed) return
    setMessages((current) => [
      ...current,
      { from: 'student', text: trimmed },
      { from: 'assistant', text: NOT_CONNECTED },
    ])
    setDraft('')
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    send(draft)
  }

  return (
    <section aria-label="AI assistant" className="flex min-h-[32rem] flex-col rounded-3xl border border-bark-100 bg-white shadow-sm">
      <ul className="flex-1 space-y-3 p-5">
        {messages.map((message, i) =>
          message.from === 'assistant' ? (
            <li key={i} className="flex items-start gap-2">
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-redwood-700">
                <Logo variant="white" decorative className="size-6" />
              </span>
              <p className="max-w-[80%] rounded-2xl rounded-tl-sm bg-redwood-50 px-4 py-2 text-redwood-900">
                {message.text}
              </p>
            </li>
          ) : (
            <li key={i} className="flex justify-end">
              <p className="max-w-[80%] rounded-2xl rounded-tr-sm bg-bark-100 px-4 py-2 text-bark-900">{message.text}</p>
            </li>
          ),
        )}
      </ul>

      {messages.length === 1 && (
        <div className="flex flex-wrap gap-2 px-5 pb-3">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              onClick={() => send(example)}
              className="cursor-pointer rounded-full border border-redwood-200 px-3 py-1 text-sm text-redwood-700 hover:bg-redwood-50"
            >
              {example}
            </button>
          ))}
        </div>
      )}

      <form onSubmit={onSubmit} className="flex gap-2 border-t border-bark-100 p-3">
        <label htmlFor="assistant-input" className="sr-only">
          Message the AI assistant
        </label>
        <input
          id="assistant-input"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Describe the quarter you want…"
          className="min-w-0 flex-1 rounded-full border border-bark-200 bg-cream px-4 py-2 placeholder:text-bark-400 focus:border-redwood-400 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!draft.trim()}
          className="cursor-pointer rounded-full bg-redwood-600 px-5 py-2 font-bold text-cream hover:bg-redwood-700 disabled:cursor-default disabled:opacity-40"
        >
          Send
        </button>
      </form>
    </section>
  )
}
