import type { ReactNode } from 'react'

// The assistant's reply text, with the little Markdown Claude writes: paragraphs, "- " bullet lists
// and **bold**. Built as React elements (never as HTML), so nothing in a reply can become markup.
export function ReplyText({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let items: string[] = []
  let lines: string[] = []

  function flush() {
    if (lines.length) blocks.push(<p key={blocks.length}>{withBold(lines.join(' '))}</p>)
    if (items.length) {
      blocks.push(
        <ul key={blocks.length} className="list-disc space-y-1 pl-5">
          {items.map((item, i) => (
            <li key={i}>{withBold(item)}</li>
          ))}
        </ul>,
      )
    }
    lines = []
    items = []
  }

  for (const raw of splitInlineBullets(text).split('\n')) {
    const line = raw.trim()
    const bullet = line.match(/^[-*•]\s+(.*)$/)
    if (bullet) {
      if (lines.length) flush()
      items.push(bullet[1])
    } else if (!line) {
      flush()
    } else {
      if (items.length) flush()
      lines.push(line)
    }
  }
  flush()
  return <div className="space-y-2">{blocks}</div>
}

// "...apply: - **Math:** 26 units. - **Core:** ..." -> one bullet per line. Only a " - " right
// before bold counts, so dashes in ordinary sentences ("3-4 units", "CS 107 - CS 111") are left alone.
function splitInlineBullets(text: string): string {
  return text.replace(/\s+-\s+(?=\*\*)/g, '\n- ')
}

function withBold(text: string): ReactNode[] {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))
}
