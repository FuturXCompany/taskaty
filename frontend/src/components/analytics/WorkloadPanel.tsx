import { getWorkload } from '../../api/analytics'
import { useApi } from '../../hooks/useApi'
import { formatDate, formatHours } from '../../lib/format'
import { EmptyState } from '../ui/EmptyState'
import { ErrorState } from '../ui/ErrorState'
import { Spinner } from '../ui/Spinner'

export function WorkloadPanel({ projectId }: { projectId: string }) {
  const { data, loading, error, reload } = useApi(() => getWorkload(projectId), [projectId])

  return (
    <section className="panel" aria-label="Team workload">
      <div className="panel__header">
        <h2 className="panel__title">Workload</h2>
      </div>

      {loading ? <Spinner label="Loading workload" /> : null}
      {error ? <ErrorState message={error.message} onRetry={reload} /> : null}

      {data && data.members.length === 0 ? (
        <EmptyState title="No members to show" description="Invite teammates to see their workload." />
      ) : null}

      {data && data.members.length > 0 ? (
        <div className="workload-grid">
          {data.members.map((member) => {
            const percent = Math.min(100, Math.round(member.capacity_ratio * 100))
            return (
              <article
                key={member.user_id}
                className={`workload-card${member.over_capacity ? ' workload-card--over' : ''}`}
                aria-label={`Workload for ${member.display_name}`}
              >
                <div className="row row--between">
                  <span className="workload-card__name">{member.display_name}</span>
                  {member.over_capacity ? (
                    <span className="badge badge--overdue">Over capacity</span>
                  ) : null}
                </div>

                <div className="workload-card__stats">
                  <span>{`${member.active_task_count} active tasks`}</span>
                  <span>{`${formatHours(member.assigned_estimated_hours)} assigned`}</span>
                  <span>{`${formatHours(member.logged_hours)} logged`}</span>
                </div>

                <div>
                  <div
                    className="meter"
                    role="img"
                    aria-label={`Capacity ratio ${member.capacity_ratio}`}
                  >
                    <div
                      className={`meter__fill${member.over_capacity ? ' meter__fill--over' : ''}`}
                      style={{ width: `${percent}%` }}
                    />
                  </div>
                  <p className="card__meta">
                    {`Capacity ratio ${member.capacity_ratio.toFixed(2)} of ${formatHours(
                      member.weekly_capacity_hours,
                    )} per week`}
                  </p>
                </div>

                <div>
                  <p className="section-title">Upcoming deadlines</p>
                  {member.upcoming_deadlines.length === 0 ? (
                    <p className="card__meta">Nothing due in the next days.</p>
                  ) : (
                    <ul className="list-plain">
                      {member.upcoming_deadlines.map((deadline) => (
                        <li key={deadline.task_id}>
                          {deadline.title}{' '}
                          <span className="card__meta">
                            {`due ${formatDate(deadline.due_date)} (${deadline.days_until_due}d)`}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </article>
            )
          })}
        </div>
      ) : null}
    </section>
  )
}
