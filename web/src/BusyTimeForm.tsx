import { type FormEvent, useState } from 'react'
import type { BusyTime } from './api.ts'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

// "17:30" <-> 1050 minutes since midnight
const toMinutes = (time: string) => {
  const [h, m] = time.split(':').map(Number)
  return h * 60 + m
}

function newId(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `busy-${Date.now()}-${Math.random().toString(36).slice(2)}`
}

export function BusyTimeForm({ onAdd, onCancel }: { onAdd: (busy: BusyTime) => void; onCancel: () => void }) {
  const [label, setLabel] = useState('')
  const [days, setDays] = useState<string[]>([])
  const [start, setStart] = useState('17:00')
  const [end, setEnd] = useState('18:00')

  const problem =
    days.length === 0 ? 'Pick at least one day.' : toMinutes(end) <= toMinutes(start) ? 'End after it starts.' : null

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (problem) return
    onAdd({
      id: newId(),
      label: label.trim() || 'Busy',
      days: DAYS.filter((d) => days.includes(d)),
      start_minute: toMinutes(start),
      end_minute: toMinutes(end),
    })
  }

  const toggle = (day: string) =>
    setDays((current) => (current.includes(day) ? current.filter((d) => d !== day) : [...current, day]))

  return (
    <form onSubmit={onSubmit} aria-label="Add busy time" className="animate-enter mt-3 space-y-3 rounded-2xl bg-bark-50 p-3 text-sm">
      <label className="block">
        <span className="font-semibold text-bark-700">What is it?</span>
        <input
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          maxLength={40}
          placeholder="Gym, work, lab shift…"
          className="mt-1 w-full rounded-full border border-bark-200 bg-white px-3 py-1.5 placeholder:text-bark-300 focus:border-redwood-400 focus:outline-none"
        />
      </label>

      <fieldset>
        <legend className="font-semibold text-bark-700">Days</legend>
        <div className="mt-1 flex flex-wrap gap-1">
          {DAYS.map((day) => (
            <button
              key={day}
              type="button"
              aria-pressed={days.includes(day)}
              onClick={() => toggle(day)}
              className={`cursor-pointer rounded-full px-2.5 py-1 font-label text-xs font-bold ${
                days.includes(day) ? 'bg-redwood-600 text-cream' : 'bg-white text-bark-600 hover:bg-bark-100'
              }`}
            >
              {day}
            </button>
          ))}
        </div>
      </fieldset>

      <div className="flex flex-wrap gap-3">
        <label>
          <span className="font-semibold text-bark-700">From</span>
          <input
            type="time"
            value={start}
            onChange={(event) => setStart(event.target.value)}
            className="ml-2 rounded-full border border-bark-200 bg-white px-2 py-1"
          />
        </label>
        <label>
          <span className="font-semibold text-bark-700">To</span>
          <input
            type="time"
            value={end}
            onChange={(event) => setEnd(event.target.value)}
            className="ml-2 rounded-full border border-bark-200 bg-white px-2 py-1"
          />
        </label>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="submit"
          disabled={problem !== null}
          className="cursor-pointer rounded-full bg-redwood-600 px-4 py-1.5 font-bold text-cream hover:bg-redwood-700 disabled:cursor-default disabled:opacity-40"
        >
          Add busy time
        </button>
        <button type="button" onClick={onCancel} className="cursor-pointer px-2 text-bark-500 hover:text-bark-700">
          Cancel
        </button>
        {problem && <span className="text-xs text-bark-500">{problem}</span>}
      </div>
    </form>
  )
}
