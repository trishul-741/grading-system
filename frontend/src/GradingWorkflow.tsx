import { Link } from 'react-router-dom';
import { ArrowUpRight, ChevronDown, Code2, Info, RefreshCw, Sparkles } from 'lucide-react';
import { submissionPath } from './api';
import { Badge, Empty, ErrorBox, Loading, Notice, pretty, Section, useAction, useResource, useSession } from './ui';

interface Engine { engine: 'OBJECTIVE' | 'LLM'; required: boolean; configured: boolean; worker_status: string; can_queue: boolean; blockers: string[]; latest_run: null | { id: string; status: string } }
interface Workflow { finalized: boolean; engines: Engine[]; note: string }
export function GradingWorkflow({ assignmentId, submissionId, onOpenRun }: { assignmentId: string; submissionId: string; onOpenRun: (engine: 'objective' | 'llm', id: string) => void }) {
  const { user, demo } = useSession();
  if (user.role === 'STUDENT' || demo) return null;
  return <WorkflowPanel assignmentId={assignmentId} submissionId={submissionId} onOpenRun={onOpenRun}/>;
}
function WorkflowPanel({ assignmentId, submissionId, onOpenRun }: { assignmentId: string; submissionId: string; onOpenRun: (engine: 'objective' | 'llm', id: string) => void }) {
  const path = `${submissionPath(assignmentId, submissionId)}/grading-workflow`;
  const query = useResource<Workflow>(path, true, d => !!d?.engines.some(e => ['QUEUED', 'RUNNING'].includes(e.latest_run?.status || '')));
  const action = useAction();
  return <Section title="Grading workflow" subtitle="Submission → evidence engines → review → final grade" action={<button className="button subtle" onClick={() => void query.refetch()}><RefreshCw size={14} aria-hidden="true"/>Refresh</button>}>
    <ErrorBox error={query.error} retry={() => void query.refetch()}/><ErrorBox error={action.error}/>
    {query.isPending ? <Loading/> : query.data && <>
      <div className="workflow-engines">
        {query.data.engines.map(engine => {
          const isLLM = engine.engine === 'LLM';
          const run = engine.latest_run;
          return <article className="engine-card" key={engine.engine} aria-labelledby={`engine-title-${engine.engine}`}>
            <header className="engine-card-header">
              <div className="engine-card-heading">
                <span className="engine-card-icon" aria-hidden="true">{isLLM ? <Sparkles size={19}/> : <Code2 size={19}/>}</span>
                <div>
                  <h3 id={`engine-title-${engine.engine}`}>{isLLM ? 'LLM rubric grading' : 'Objective execution'}</h3>
                  <p className="engine-requirement">{engine.required ? 'Required by rubric' : 'Not required'}</p>
                </div>
              </div>
              {run && <Badge value={run.status}/>}
            </header>

            <dl className="engine-metadata">
              <div>
                <dt>Configuration</dt>
                <dd className={engine.configured ? 'engine-config-ready' : 'danger-text'}><span className="status-dot" aria-hidden="true"/>{engine.configured ? 'Available' : 'Unavailable'}</dd>
              </div>
              <div>
                <dt>Worker status</dt>
                <dd>{pretty(engine.worker_status || 'UNKNOWN')}</dd>
              </div>
            </dl>

            {run ? <details className="engine-run-details">
              <summary>Run details<ChevronDown size={14} aria-hidden="true"/></summary>
              <div><span>Run ID</span><code>{run.id}</code></div>
            </details> : <p className="engine-no-run">No run recorded.</p>}

            {engine.blockers.length > 0 && <div className="engine-blockers">
              <Info size={15} aria-hidden="true"/>
              <ul>{engine.blockers.map(blocker => <li key={blocker}>{blocker}</li>)}</ul>
            </div>}

            <footer className="engine-card-actions">
              <button className="button primary" disabled={!engine.can_queue || action.isPending} onClick={() => action.mutate({ path: `${path}/dispatch`, body: { engine: engine.engine }, message: 'Grading run queued' }, { onSuccess: result => onOpenRun(isLLM ? 'llm' : 'objective', (result as { run_id: string }).run_id) })}>Queue {isLLM ? 'LLM evaluation' : 'objective tests'}</button>
              {run && <button className="text-button" onClick={() => onOpenRun(isLLM ? 'llm' : 'objective', run.id)}>View run and evidence<ArrowUpRight size={14} aria-hidden="true"/></button>}
            </footer>
          </article>;
        })}
      </div>
      {!query.data.engines.some(engine => engine.required) && <Empty title="No supported grading criteria">Configure TEST or LLM rubric criteria before queueing evaluations.</Empty>}
      <Notice>{query.data.note}</Notice>
      <div className="actions"><Link to={`/assignments/${assignmentId}/reviews`}>Human reviews</Link><Link to={`/assignments/${assignmentId}/experiments`}>Repeated runs and reliability analysis</Link></div>
    </>}
  </Section>;
}
