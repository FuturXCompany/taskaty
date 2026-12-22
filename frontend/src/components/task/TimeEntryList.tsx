import type { TimeEntry } from '../../api/types'
import { formatDate, formatHours } from '../../lib/format'

export interface TimeEntryListProps {
  entries: TimeEntry[]
  totalHours: number
}

export function TimeEntryList({ entries, totalHours }: TimeEntryListProps) {
  return (
    <div className="stack stack--tight">
      <p className="card__meta">Logged hours: {formatHours(totalHours)}</p>
      {entries.length === 0 ? (
        <p className="card__meta">No time logged yet.</p>
      ) : (
        <ul className="list-plain">
          {entries.map((entry) => (
            <li key={entry.id}>
              <strong>{formatHours(entry.hours)}</strong> · {entry.user.display_name} ·{' '}
              {formatDate(entry.entry_date)}
              {entry.note ? <span className="card__meta"> — {entry.note}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
