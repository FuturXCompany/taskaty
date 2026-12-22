import { getMilestoneProgress } from '../../api/analytics'
import { useApi } from '../../hooks/useApi'
import { formatDate, formatHours } from '../../lib/format'
import { EmptyState } from '../ui/EmptyState'
import { ErrorState } from '../ui/ErrorState'
import { Spinner } from '../ui/Spinner'

export function MilestoneProgress({ projectId }: { projectId: string }) {
  const { data, loading, error, reload } = useApi(
    () => getMilestoneProgress(projectId),
    [projectId],
  )

  return (
    <section className="panel" aria-label="Milestone progress">
      <div className="panel__header">
        <h2 className="panel__title">Milestone progress</h2>
      </div>

      {loading ? <Spinner label="Loading milestones" /> : null}
      {error ? <ErrorState message={error.message} onRetry={reload} /> : null}

      {data && data.milestones.length === 0 ? (
        <EmptyState title="No milestones yet" description="Add a milestone to track progress." />
      ) : null}

      {data && data.milestones.length > 0
        ? data.milestones.map((milestone) => (
            <div className="progress-row" key={milestone.milestone_id}>
              <div className="progress-row__head">
                <span>
                  {milestone.title}{' '}
                  {milestone.is_overdue ? <span className="badge badge--overdue">Overdue</span> : null}
                </span>
                <span>{milestone.completion_percent}%</span>
              </div>
              <div
                className="meter"
                role="progressbar"
                aria-valuenow={milestone.completion_percent}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label={`${milestone.title} completion`}
              >
                <div
                  className="meter__fill"
                  style={{ width: `${Math.min(100, milestone.completion_percent)}%` }}
                />
              </div>
              <p className="card__meta">
                {milestone.completed_task_count}/{milestone.task_count} tasks ·{' '}
                {formatHours(milestone.logged_hours)} of {formatHours(milestone.estimated_hours)} logged ·
                target {formatDate(milestone.target_date)}
              </p>
            </div>
          ))
        : null}
    </section>
  )
}
