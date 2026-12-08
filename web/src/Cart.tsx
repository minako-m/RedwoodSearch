import { type PointerEvent, type Ref, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { type CourseDetail, type CourseSummary, fetchCourse, type Section, type TermSections as Term } from './api.ts'
import { courseColor } from './calendarLayout.ts'
import { TermSections } from './CourseDetail.tsx'
import { FindAFit } from './FindAFit.tsx'
import { formatUnits } from './format.ts'
import { Logo } from './Logo.tsx'
import { CART_DRAG_TYPE, planKey, QUARTER_EMOJI, type Quarter, usePlan } from './plan.ts'
import { Reveal } from './Reveal.tsx'

const courseName = (c: { subject: string; code: string }) => `${c.subject} ${c.code}`

// Lets the calendar hand over a dropped course ("CS 106B") to put on the calendar.
export type CartHandle = { tryOn: (course: string) => void }
type CardHandle = { tryOnShownQuarter: () => void }

const UNDO_MS = 6000 // how long "Undo" stays after a course is swiped away

// The "Shopping cart": courses a student is considering. Each one can be dragged onto the calendar
// (or added with +) to see how it looks, and stays in the cart either way. Swiping one left removes it.
export function Cart({
  sideBySide,
  onToggleSideBySide,
  ref,
}: {
  sideBySide: boolean
  onToggleSideBySide?: () => void // left out when the screen is too narrow for side by side
  ref?: Ref<CartHandle>
}) {
  const { cart, addToCart, removeFromCart } = usePlan()
  const cards = useRef(new Map<string, CardHandle>())
  const [removed, setRemoved] = useState<CourseSummary | null>(null) // the last one, for Undo
  useImperativeHandle(ref, () => ({ tryOn: (course) => cards.current.get(course)?.tryOnShownQuarter() }))

  useEffect(() => {
    if (!removed) return
    const timer = setTimeout(() => setRemoved(null), UNDO_MS)
    return () => clearTimeout(timer)
  }, [removed])

  function remove(course: CourseSummary) {
    removeFromCart(course.subject, course.code)
    setRemoved(course)
  }
  return (
    <section aria-label="Shopping cart" className="rounded-3xl border border-bark-100 bg-white p-4 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-display text-2xl font-black text-redwood-800">
          <span aria-hidden="true">🛒 </span>Shopping cart
        </h2>
        {onToggleSideBySide && (
          <button
            type="button"
            onClick={onToggleSideBySide}
            className="flex shrink-0 cursor-pointer items-center gap-1 rounded-full border border-redwood-300 px-3 text-xs leading-6 font-bold text-redwood-700 hover:bg-redwood-50"
          >
            {sideBySide ? (
              <>
                <Arrow pointing="left" /> Back under calendar
              </>
            ) : (
              <>
                Open side-by-side <Arrow pointing="right" />
              </>
            )}
          </button>
        )}
      </div>

      {removed && (
        <p role="status" className="animate-enter mt-2 flex items-center justify-between gap-2 rounded-full bg-bark-800 py-1 pr-1 pl-3 text-xs text-cream">
          <span>Removed {courseName(removed)} from your cart.</span>
          <button
            type="button"
            onClick={() => {
              addToCart(removed)
              setRemoved(null)
            }}
            className="cursor-pointer rounded-full bg-cream px-2.5 font-label leading-6 font-bold text-bark-800 hover:bg-white"
          >
            Undo
          </button>
        </p>
      )}

      {cart.length === 0 ? (
        <div className="animate-enter mt-3 flex items-center gap-3 rounded-2xl bg-bark-50 px-4 py-3 text-sm text-bark-500">
          <Logo variant="green" decorative className="size-10 shrink-0 opacity-80" />
          <p>
            Shopping around? Open a course and press <span className="font-bold">🛒 Add to cart</span> to keep it here.
          </p>
        </div>
      ) : (
        <>
          <p className="mt-1 text-xs text-bark-500">
            Drag a course's <span aria-hidden="true">⠿ </span>handle onto your week, or press +, to see how it fits.
            Swipe left to remove it.
          </p>
          <ul className="mt-3 space-y-2">
            {cart.map((course, i) => (
              <CartCard
                key={courseName(course)}
                ref={(card) => {
                  if (card) cards.current.set(courseName(course), card)
                  else cards.current.delete(courseName(course))
                }}
                course={course}
                delay={Math.min(i, 10) * 40}
                onRemove={remove}
              />
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function Arrow({ pointing }: { pointing: 'left' | 'right' }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      className={`size-3.5 ${pointing === 'left' ? 'rotate-180' : ''}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M2 8h11M9 4l4 4-4 4" />
    </svg>
  )
}

// The kinds of section a student picks one of (lecture, discussion, ...), the same grouping the
// course details use. By-arrangement sections can't go on the calendar, so they're left out.
function choiceGroups(sections: Section[]): Section[][] {
  const byComponent = new Map<string, Section[]>()
  for (const section of sections.filter((s) => s.timing !== 'arranged')) {
    byComponent.set(section.component, [...(byComponent.get(section.component) ?? []), section])
  }
  return [...byComponent.values()]
}

// Swiping a card left by this much removes it; less springs back. A move starts counting as a swipe
// once it's this far sideways (and more sideways than up or down, so scrolling still works).
const SWIPE_REMOVE_PX = 90
const SWIPE_START_PX = 8
const REVEAL_PX = 96 // how far the card slides open when its Remove button has keyboard focus
const SLIDE_OUT_MS = 250

function CartCard({
  course,
  delay,
  onRemove,
  ref,
}: {
  course: CourseSummary
  delay: number
  onRemove: (course: CourseSummary) => void
  ref: Ref<CardHandle>
}) {
  const plan = usePlan()
  const [detail, setDetail] = useState<CourseDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState(false) // the section picker
  const [dragging, setDragging] = useState(false)
  const [offset, setOffset] = useState(0) // how far the card is swiped left, in pixels (0 or less)
  const [swiping, setSwiping] = useState(false)
  const [removing, setRemoving] = useState(false)
  const card = useRef<HTMLLIElement>(null)
  const swipe = useRef<{ x: number; y: number } | null>(null) // where the pointer went down
  const suppressClick = useRef(false)
  const name = courseName(course)
  const onCalendar = plan.planned.filter(
    (p) => p.subject === course.subject && p.code === course.code && p.quarter === plan.quarter,
  )

  async function load(): Promise<CourseDetail | null> {
    if (detail) return detail
    try {
      const loaded = await fetchCourse(course.subject, course.code)
      setDetail(loaded)
      setError(null)
      return loaded
    } catch (e) {
      setError((e as Error).message)
      setOpen(true)
      return null
    }
  }

  // "+" or a drop on the calendar: put the course on the calendar for `quarter`. A kind of section
  // with only one choice (often the lecture) is added right away; any real choice opens the picker.
  async function tryOn(quarter: Quarter) {
    plan.setQuarter(quarter)
    const loaded = await load()
    if (!loaded) return
    const term = loaded.terms.find((t) => t.quarter === quarter)
    const groups = term ? choiceGroups(term.sections) : []
    for (const group of groups) {
      if (group.length === 1 && term) addSection(loaded, term, group[0])
    }
    if (groups.length === 0 || groups.some((group) => group.length > 1)) setOpen(true)
  }

  function addSection(loaded: CourseDetail, term: Term, section: Section) {
    plan.add({
      key: planKey(term.term, section),
      subject: loaded.subject,
      code: loaded.code,
      title: loaded.title,
      term: term.term,
      quarter: term.quarter as Quarter,
      section,
    })
  }

  function togglePicker() {
    if (open) return setOpen(false)
    setOpen(true)
    void load()
  }

  // Dropped on the calendar: the quarter on screen, with the card scrolled into view for the picker.
  useImperativeHandle(ref, () => ({
    tryOnShownQuarter: () => {
      void tryOn(plan.quarter)
      card.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
    },
  }))

  function remove() {
    setRemoving(true)
    setTimeout(() => onRemove(course), SLIDE_OUT_MS)
  }

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0 || removing) return
    swipe.current = { x: e.clientX, y: e.clientY }
  }

  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const start = swipe.current
    if (!start) return
    const dx = e.clientX - start.x
    const dy = e.clientY - start.y
    if (!swiping) {
      if (Math.abs(dy) > SWIPE_START_PX && Math.abs(dy) > Math.abs(dx)) swipe.current = null // scrolling
      if (dx > -SWIPE_START_PX || Math.abs(dx) < Math.abs(dy)) return
      setSwiping(true)
      e.currentTarget.setPointerCapture?.(e.pointerId)
    }
    setOffset(Math.min(0, dx))
  }

  function onPointerUp() {
    swipe.current = null
    if (!swiping) return
    setSwiping(false)
    suppressClick.current = true // the swipe isn't also a click on whatever it started on
    if (offset <= -SWIPE_REMOVE_PX) remove()
    else setOffset(0)
  }

  return (
    <li
      ref={card}
      style={{ animationDelay: `${delay}ms` }}
      className={`animate-enter relative overflow-hidden rounded-2xl shadow-sm transition duration-300 ${
        dragging ? 'scale-95 rotate-1 opacity-60' : ''
      } ${removing ? 'opacity-0' : ''}`}
    >
      {/* Shows as the card slides left. Its button is how a keyboard removes a course: focusing it
          slides the card open. */}
      {/* Hidden while the card is at rest, or its edge peeks out around the card's rounded corners. */}
      <div
        className={`absolute inset-px flex items-center justify-end rounded-2xl bg-rose-500 pr-3 text-white transition-opacity duration-150 ${
          offset < 0 || removing ? 'opacity-100' : 'opacity-0'
        }`}
      >
        <button
          type="button"
          onClick={remove}
          onFocus={() => setOffset(-REVEAL_PX)}
          onBlur={() => !removing && setOffset(0)}
          aria-label={`Remove ${name} from cart`}
          className="cursor-pointer rounded-full px-2 font-label text-xs leading-6 font-bold focus-visible:outline-2 focus-visible:outline-white"
        >
          <span aria-hidden="true">🗑️ </span>Remove
        </button>
      </div>
      <div
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={() => {
          swipe.current = null
          setSwiping(false)
          setOffset(0)
        }}
        onClickCapture={(e) => {
          if (!suppressClick.current) return
          suppressClick.current = false
          e.stopPropagation()
          e.preventDefault()
        }}
        style={{ transform: removing ? 'translateX(-100%)' : `translateX(${offset}px)` }}
        className={`relative touch-pan-y rounded-2xl select-none ${courseColor(course.subject, course.code)} ${
          swiping ? '' : 'transition-transform duration-300 ease-(--ease-soft)'
        }`}
      >
        <div className="flex items-start gap-2 px-3 py-2.5">
          {/* Only the handle drags onto the calendar, so a sideways move on the card is always a swipe. */}
          <span
            draggable
            onDragStart={(e) => {
              e.dataTransfer.setData(CART_DRAG_TYPE, name)
              e.dataTransfer.effectAllowed = 'copy'
              if (card.current) e.dataTransfer.setDragImage?.(card.current, 16, 16)
              setDragging(true)
            }}
            onDragEnd={() => setDragging(false)}
            title="Drag onto your week"
            className="-my-1 -ml-1 cursor-grab px-1 py-1 text-base leading-none opacity-50 hover:opacity-90 active:cursor-grabbing"
          >
            <span aria-hidden="true">⠿</span>
          </span>
          <button
            type="button"
            aria-expanded={open}
            onClick={togglePicker}
            className="min-w-0 flex-1 cursor-pointer text-left focus-visible:outline-2 focus-visible:outline-redwood-400"
          >
            <span className="block font-label text-sm font-bold">{name}</span>
            <span className="block font-display text-sm leading-snug font-bold">{course.title}</span>
            <span className="mt-1.5 flex flex-wrap gap-1 font-label text-[11px] font-semibold">
              <span className="rounded-full bg-white/60 px-1.5">{formatUnits(course.units_min, course.units_max)}</span>
              {course.terms.map((quarter) => (
                <span
                  key={quarter}
                  className={`rounded-full px-1.5 ${quarter === plan.quarter ? 'bg-white shadow-sm' : 'bg-white/40 opacity-70'}`}
                >
                  <span aria-hidden="true">{QUARTER_EMOJI[quarter]} </span>
                  {quarter}
                </span>
              ))}
            </span>
          </button>
          {onCalendar.length > 0 ? (
            <button
              type="button"
              onClick={() => onCalendar.forEach((p) => plan.remove(p.key))}
              aria-label={`Take ${name} off the calendar`}
              className="animate-pop shrink-0 cursor-pointer rounded-full bg-redwood-600 px-2 font-label text-xs leading-6 font-bold whitespace-nowrap text-cream shadow-sm hover:bg-redwood-700"
            >
              On calendar <span aria-hidden="true">✕</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void tryOn(plan.quarter)}
              aria-label={`Add ${name} to calendar`}
              className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-full bg-white text-xl leading-none font-black shadow-sm transition hover:scale-110 hover:shadow-md"
            >
              +
            </button>
          )}
        </div>
        <Reveal open={open}>
          <div className="mx-2 mb-2 rounded-xl bg-white/85 px-3 py-2 text-sm text-bark-700 select-text">
            <Picker detail={detail} error={error} quarter={plan.quarter} onTryQuarter={(q) => void tryOn(q)} />
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="mt-2 cursor-pointer text-xs font-bold text-redwood-700 hover:underline"
            >
              Done
            </button>
          </div>
        </Reveal>
      </div>
    </li>
  )
}

// The sections of the quarter on screen, to pick from, or the quarters the course is offered in.
function Picker({
  detail,
  error,
  quarter,
  onTryQuarter,
}: {
  detail: CourseDetail | null
  error: string | null
  quarter: Quarter
  onTryQuarter: (quarter: Quarter) => void
}) {
  if (error) return <p>{error}</p>
  if (!detail) return <p className="animate-pulse text-bark-400">Loading…</p>
  const term = detail.terms.find((t) => t.quarter === quarter)
  if (!term) {
    return (
      <div>
        <p>Not offered in {quarter}. Try it in:</p>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {detail.terms.map((t) => (
            <button
              key={t.term}
              type="button"
              onClick={() => onTryQuarter(t.quarter as Quarter)}
              className="cursor-pointer rounded-full border border-redwood-300 px-2.5 font-label text-xs leading-6 font-bold text-redwood-700 hover:bg-redwood-50"
            >
              <span aria-hidden="true">{QUARTER_EMOJI[t.quarter]} </span>
              {t.quarter}
            </button>
          ))}
        </div>
      </div>
    )
  }
  const groups = choiceGroups(term.sections)
  return (
    <div>
      <p className="font-semibold text-bark-600">
        {groups.length === 0
          ? `By arrangement only in ${quarter}, so there's nothing to put on the calendar.`
          : groups.some((group) => group.length > 1)
            ? `Pick a section of each kind for ${quarter}:`
            : `${quarter} sections:`}
      </p>
      <TermSections context={{ course: detail, term }} />
      {groups.length > 0 && <FindAFit course={detail} term={term} />}
    </div>
  )
}
