import { useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { getVelocity, type VelocityPeriod } from '../../api/analytics'
import { useApi } from '../../hooks/useApi'
import { EmptyState } from '../ui/EmptyState'
import { ErrorState } from '../ui/ErrorState'
import { Spinner } from '../ui/Spinner'

const PERIODS: Array<{ value: VelocityPeriod; label: string }> = [
  { value: 'day', label: 'Day' },
  { value: 'week', label: 'Week' },
  { value: 'month', label: 'Month' },
]

export function VelocityChart({ projectId }: { projectId: string }) {
  const [period, setPeriod] = useState<VelocityPeriod>('week')
  const { data, loading, error, reload } = useApi(
    () => getVelocity(projectId, period),
    [projectId, period],
  )

  return (
    <section className="panel" aria-label="Completion and velocity">
      <div className="panel__header">
        <h2 className="panel__title">Completion and velocity</h2>
        <div className="segmented" role="group" aria-label="Velocity period">
          {PERIODS.map((option) => (
            <button
              key={option.value}
              type="button"
              className={`segmented__option${period === option.value ? ' segmented__option--active' : ''}`}
              aria-pressed={period === option.value}
              onClick={() => setPeriod(option.value)}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>

      {loading ? <Spinner label="Loading velocity" /> : null}
      {error ? <ErrorState message={error.message} onRetry={reload} /> : null}

      {data && data.buckets.length === 0 ? (
        <EmptyState title="No activity in this period" description="Try a wider period." />
      ) : null}

      {data && data.buckets.length > 0 ? (
        <>
          <p className="card__meta" style={{ marginBottom: 8 }}>
            {data.project.completed_total} completed · {data.project.pending_total} pending ·{' '}
            {data.project.average_completed_per_bucket} per {data.period}
          </p>
          <div style={{ width: '100%', height: 260 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.buckets} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e6eaf0" />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="completed_count" name="Completed" fill="#2f6fed" />
                <Bar dataKey="pending_count" name="Pending" fill="#c9d3e3" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </>
      ) : null}
    </section>
  )
}
