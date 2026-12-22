import type { AttachmentSummary } from '../../api/types'
import { formatBytes, formatDate } from '../../lib/format'

export function AttachmentList({ attachments }: { attachments: AttachmentSummary[] }) {
  if (attachments.length === 0) return <p className="card__meta">No attachments.</p>
  return (
    <ul className="list-plain">
      {attachments.map((attachment) => (
        <li key={attachment.id}>
          <a href={`/api/attachments/${attachment.id}/content`} target="_blank" rel="noreferrer">
            {attachment.filename}
          </a>{' '}
          <span className="card__meta">
            {formatBytes(attachment.size_bytes)} · {formatDate(attachment.created_at)}
          </span>
        </li>
      ))}
    </ul>
  )
}
