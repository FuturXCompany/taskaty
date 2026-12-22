import { useState } from 'react'
import { downloadStatusReportCsv, getStatusReport } from '../../api/analytics'
import { toApiError } from '../../api/client'
import { useApi } from '../../hooks/useApi'
import { formatDate, formatHours } from '../../lib/format'
import { Button } from '../ui/Button'
import { EmptyState } from '../ui/EmptyState'
import { ErrorState } from '../ui/ErrorState'
import { Spinner } from '../ui/Spinner'

/** Hands a blob to the browser as a file download. */
export function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

export function StatusReportPanel({ projectId }: { projectId: string }) {
  const { data, loading, error, reload } = useApi(() => getStatusReport(projectId), [projectId])
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState<string | null>(null)

  const downloadCsv = async () => {
    setDownloading(true)
    setDownloadError(null)
    try {
      const { blob, filename } = await downloadStatusReportCsv(projectId)
      triggerDownload(blob, filename)
    } catch (cause) {
      setDownloadError(toApiError(cause).message)
    } finally {
      setDownloading(false)
    }
  }

  return (
    <section className="panel" aria-label="Status report">
      <div className="panel__header">
        <h2 className="panel__title">Status report</h2>
        <Button variant="secondary" size="sm" busy={downloading} onClick={() => void downloadCsv()}>
          Download CSV
        </Button>
      </div>

      {downloadError ? (
        <p className="form-error" role="alert">
          {downloadError}
        </p>
      ) : null}

      {loading ? <Spinner label="Loading status report" /> : null}
      {error ? <ErrorState message={error.message} onRetry={reload} /> : null}

      {data ? (
        <div className="stack stack--tight">
          <div className="workload-card__stats">
            <span>{data.summary.completed_count} completed</span>
            <span>{data.summary.delayed_count} delayed</span>
            <span>{data.summary.blocker_count} blockers</span>
            <span>{formatHours(data.summary.total_logged_hours)} logged</span>
          </div>

          <div>
            <p className="section-title">Completed</p>
            {data.completed.length === 0 ? (
              <p className="card__meta">Nothing completed in this window.</p>
            ) : (
              <ul className="list-plain">
                {data.completed.map((row) => (
                  <li key={row.task_id}>
                    {row.title}{' '}
                    <span className="card__meta">
                      {formatDate(row.completed_at)} · {formatHours(row.logged_hours)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <p className="section-title">Delayed</p>
            {data.delayed.length === 0 ? (
              <p className="card__meta">Nothing is overdue.</p>
            ) : (
              <ul className="list-plain">
                {data.delayed.map((row) => (
                  <li key={row.task_id}>
                    {row.title}{' '}
                    <span className="badge badge--overdue">{row.days_overdue}d overdue</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <p className="section-title">Blockers</p>
            {data.blockers.length === 0 ? (
              <p className="card__meta">No blockers reported.</p>
            ) : (
              <ul className="list-plain">
                {data.blockers.map((row) => (
                  <li key={row.comment_id}>
                    <strong>{row.task_title}</strong> — {row.body}{' '}
                    <span className="card__meta">({row.author})</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : null}

      {!loading && !error && !data ? <EmptyState title="No report available" /> : null}
    </section>
  )
}
