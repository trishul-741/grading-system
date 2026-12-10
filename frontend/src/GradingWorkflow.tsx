import { Link } from 'react-router-dom';
import { submissionPath } from './api';
import { Badge, Empty, ErrorBox, Loading, Notice, Section, useAction, useResource, useSession } from './ui';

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
  return <Section title="Grading workflow" subtitle="Submission → evidence engines → review → final grade" action={<button className="button subtle" onClick={() => void query.refetch()}>Refresh</button>}>
    <ErrorBox error={query.error} retry={() => void query.refetch()}/><ErrorBox error={action.error}/>
    {query.isPending ? <Loading/> : query.data && <><div className="assignment-grid">{query.data.engines.map(e => <article className="grade-mapping" key={e.engine}>
      <h3>{e.engine === 'OBJECTIVE' ? 'Objective execution' : 'LLM rubric grading'}</h3><span className="pill">{e.required ? 'Required by rubric' : 'Not required'}</span>
      <p className="muted">Configuration: {e.configured ? 'available' : 'unavailable'} · Worker liveness: unknown</p>
      {e.latest_run ? <><Badge value={e.latest_run.status}/><p className="small">Run ID: <code>{e.latest_run.id}</code></p><button className="text-button" onClick={() => onOpenRun(e.engine === 'LLM' ? 'llm' : 'objective', e.latest_run!.id)}>View run and evidence</button></> : <p>No run recorded.</p>}
      {e.blockers.length > 0 && <ul className="limitations">{e.blockers.map(b => <li key={b}>{b}</li>)}</ul>}
      <button className="button primary" disabled={!e.can_queue || action.isPending} onClick={() => action.mutate({ path: `${path}/dispatch`, body: { engine: e.engine }, message: 'Grading run queued' }, { onSuccess: result => onOpenRun(e.engine === 'LLM' ? 'llm' : 'objective', (result as { run_id: string }).run_id) })}>Queue {e.engine === 'LLM' ? 'LLM evaluation' : 'objective tests'}</button>
    </article>)}</div>{!query.data.engines.some(e => e.required) && <Empty title="No supported grading criteria">Configure TEST or LLM rubric criteria before queueing evaluations.</Empty>}<Notice>{query.data.note}</Notice><div className="actions"><Link to={`/assignments/${assignmentId}/reviews`}>Human reviews</Link><Link to={`/assignments/${assignmentId}/experiments`}>Repeated runs and reliability analysis</Link></div></>}
  </Section>;
}
