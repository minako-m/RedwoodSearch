import { useState } from 'react'
import type { Proposal, ProposedSection } from './api.ts'
import { componentName, formatTime, formatUnits } from './format.ts'
import { QUARTER_EMOJI, type Quarter, usePlan } from './plan.ts'

// A calendar change the assistant proposed. Every time and unit shown here comes from the database;
// nothing changes until the student clicks Apply.
export function ProposalCard({ proposal }: { proposal: Proposal }) {
  const plan = usePlan()
  const [status, setStatus] = useState<'open' | 'applied' | 'dismissed'>('open')

  function apply() {
    for (const item of proposal.remove) plan.remove(item.key)
    for (const item of proposal.add) {
      plan.add({
        key: item.key,
        subject: item.subject,
        code: item.code,
        title: item.title,
        term: item.term,
        quarter: item.quarter as Quarter,
        section: item.section,
      })
    }
    plan.setQuarter(proposal.quarter as Quarter)
    setStatus('applied')
  }

  return (
    <div
      role="region"
      aria-label={`Proposed changes for ${proposal.quarter}`}
      className={`rounded-2xl border bg-white p-4 shadow-sm transition duration-500 ${status === 'open' ? 'border-redwood-200' : 'border-bark-100 opacity-80'}`}
    >
      <h4 className="text-lg font-bold text-redwood-800">
        <span aria-hidden="true">{QUARTER_EMOJI[proposal.quarter]} </span>
        Proposed changes for {proposal.quarter}
      </h4>
      <ul className="mt-2 space-y-1 text-sm">
        {proposal.remove.map((item) => (
          <ChangeRow key={item.key} sign="−" item={item} />
        ))}
        {proposal.add.map((item) => (
          <ChangeRow key={item.key} sign="+" item={item} />
        ))}
      </ul>
      <p className="mt-2 text-xs text-bark-500">
        {proposal.quarter} total after this change: {formatUnits(proposal.units_min, proposal.units_max)}.
        {proposal.checked && ' Adds no conflicts with your other classes or busy times.'}
      </p>
      {proposal.notes.map((note) => (
        <p key={note} className="mt-1 text-xs text-amber-800">
          {note}
        </p>
      ))}
      <div className="mt-3 flex items-center gap-2">
        {status === 'open' && (
          <>
            <button
              type="button"
              onClick={apply}
              className="cursor-pointer rounded-full bg-redwood-600 px-4 py-1.5 text-sm font-bold text-cream hover:bg-redwood-700"
            >
              Apply
            </button>
            <button
              type="button"
              onClick={() => setStatus('dismissed')}
              className="cursor-pointer rounded-full px-3 py-1.5 text-sm text-bark-500 hover:bg-bark-50 hover:text-bark-700"
            >
              Dismiss
            </button>
          </>
        )}
        {status === 'applied' && <p className="animate-pop text-sm font-semibold text-redwood-700">✓ Applied to your calendar</p>}
        {status === 'dismissed' && <p className="animate-enter text-sm text-bark-500">Dismissed. Nothing changed.</p>}
      </div>
    </div>
  )
}

function ChangeRow({ sign, item }: { sign: '+' | '−'; item: ProposedSection }) {
  const { section } = item
  const times = section.meetings
    .filter((m) => m.start_minute !== null && m.end_minute !== null)
    .map((m) => `${m.days.join(' ')} ${formatTime(m.start_minute ?? 0)}–${formatTime(m.end_minute ?? 0)}`)
  const when = times.join(', ') || (section.timing === 'arranged' ? 'By arrangement' : 'Time TBA')
  return (
    <li className="flex gap-2">
      <span
        aria-label={sign === '+' ? 'add' : 'remove'}
        className={`w-4 shrink-0 text-center font-bold ${sign === '+' ? 'text-redwood-600' : 'text-bark-500'}`}
      >
        {sign}
      </span>
      <span className={sign === '−' ? 'text-bark-500 line-through decoration-bark-300' : 'text-bark-800'}>
        <span className="font-label font-semibold">
          {item.subject} {item.code}
        </span>{' '}
        {componentName(section.component)} {section.section_number} · {when}
      </span>
    </li>
  )
}
