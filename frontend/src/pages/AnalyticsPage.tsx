import { Link, useParams } from 'react-router-dom'
import { getProject } from '../api/projects'
import { MilestoneProgress } from '../components/analytics/MilestoneProgress'
import { StatusReportPanel } from '../components/analytics/StatusReportPanel'
import { VelocityChart } from '../components/analytics/VelocityChart'
import { WorkloadPanel } from '../components/analytics/WorkloadPanel'
import { useApi } from '../hooks/useApi'

export function AnalyticsPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const project = useApi(() => getProject(projectId), [projectId])

  return (
    <main className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Team analytics</h1>
          <p className="page__subtitle">{project.data?.name ?? 'Project'}</p>
        </div>
        <Link to={`/projects/${projectId}`}>Back to project</Link>
      </header>

      <div className="stack">
        <WorkloadPanel projectId={projectId} />
        <VelocityChart projectId={projectId} />
        <MilestoneProgress projectId={projectId} />
        <StatusReportPanel projectId={projectId} />
      </div>
    </main>
  )
}
