import { Fragment, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, assignmentPath, submissionPath } from './api';
import { Badge, DataView, Empty, ErrorBox, Loading, Modal, Notice, Section, date, useAction, useResource, useSession } from './ui';
import type { Assignment, Rubric, TestCase, User } from './types';

export const canManageGrades = (user: User, assignment: Assignment) => user.role === 'ADMIN' || user.role === 'INSTRUCTOR' && assignment.created_by === user.id;
export const isMissingGrade = (error: unknown) => error instanceof ApiError && error.status === 404;
interface Mapping { criterion_id: string; source: 'OBJECTIVE' | 'LLM'; objective_test_ids: string[]; semantic_scope_ids: string[]; semantic_scope_statement: string }
interface Approval { id: string; configuration_version: number; approved_at: string; mapping_snapshot: Mapping[] }
interface FinalGrade { id: string; final_percentage: string | number; finalized_at: string; configuration_version: number; component_breakdown: Record<string, unknown>[] }
interface FinalGradePreview {
  final_percentage: string | number;
  configuration_version: number;
  objective_run_id: string | null;
  llm_run_id: string | null;
  checks: string[];
  components: { source: string; rubric_weight: string | number; score_percentage: string | number; weighted_contribution: string | number }[];
}
interface ReleaseReceipt { id: string; released_at: string }
interface ReleasedGrade { final_percentage: string | number; feedback: string; objective_summary: null | { passed_tests: number; total_tests: number; summary: string } }
interface GradeReadiness {
  configuration_version: number;
  aggregation_approval: { id: string; configuration_version: number } | null;
  engines: { engine: 'OBJECTIVE' | 'LLM'; required: boolean; can_queue?: boolean; blockers?: string[]; latest_run: { id: string; status: string; configuration_version: number } | null }[];
}

export function evaluationsNeedingRefresh(workflow: GradeReadiness) {
  if (workflow.aggregation_approval?.configuration_version !== workflow.configuration_version) return [];
  return workflow.engines.filter(engine => engine.required
    && !['QUEUED', 'RUNNING'].includes(engine.latest_run?.status || '')
    && (engine.latest_run?.status !== 'COMPLETED'
      || engine.latest_run.configuration_version !== workflow.configuration_version));
}

export function finalGradeSelection(workflow: GradeReadiness) {
  if (finalizationBlocker(workflow)) return null;
  return {
    objective_run_id: workflow.engines.find(e => e.required && e.engine === 'OBJECTIVE')?.latest_run?.id ?? null,
    llm_run_id: workflow.engines.find(e => e.required && e.engine === 'LLM')?.latest_run?.id ?? null,
  };
}

export function finalizationBlocker(workflow: GradeReadiness): string | null {
  const version = workflow.configuration_version;
  if (workflow.aggregation_approval?.configuration_version !== version) {
    return `Approve the rubric-to-evidence mapping for configuration ${version} before finalizing this grade.`;
  }
  const required = workflow.engines.filter(engine => engine.required);
  if (!required.length) return 'Configure supported rubric criteria before finalizing a grade.';
  if (required.some(engine => engine.latest_run?.status !== 'COMPLETED')) {
    return 'Complete the required grading engines using the grading workflow above.';
  }
  if (required.some(engine => engine.latest_run?.configuration_version !== version)) {
    return `Run the required grading engines again for approved configuration ${version}. Earlier runs use a different configuration.`;
  }
  return null;
}

export function suggestedMapping(rubric: Rubric, previous?: Mapping): { scopes: string; statement: string } {
  if (previous) return { scopes: previous.semantic_scope_ids.join(', '), statement: previous.semantic_scope_statement };
  const name = rubric.criterion.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'criterion';
  return {
    scopes: `${name}-${rubric.id.slice(0, 8)}`,
    statement: (rubric.description?.trim() || rubric.criterion.trim()).slice(0, 1000),
  };
}

export function buildMappings(rubrics: Rubric[], tests: TestCase[], data: FormData): Mapping[] {
  const seen = new Set<string>();
  return rubrics.map(r => {
    if (!['TEST', 'LLM'].includes(r.evaluation_type)) throw new Error('HYBRID criteria are not supported for final-grade aggregation.');
    const scopes = String(data.get(`scope-${r.id}`) || '').split(',').map(s => s.trim()).filter(Boolean);
    if (!scopes.length || scopes.length > 16) throw new Error('Provide 1–16 scope identifiers per criterion.');
    for (const scope of scopes) {
      if (seen.has(scope.toLowerCase())) throw new Error('Scope identifiers must be unique across all criteria.');
      seen.add(scope.toLowerCase());
    }
    const statement = String(data.get(`statement-${r.id}`) || '').trim();
    if (!statement || statement.length > 1000) throw new Error('Each criterion needs a scope statement of 1–1,000 characters.');
    const testIds = r.evaluation_type === 'TEST' ? tests.filter(t => t.status === 'APPROVED').map(t => t.id) : [];
    if (r.evaluation_type === 'TEST' && !testIds.length) throw new Error('Approve the objective test suite before creating a mapping.');
    return { criterion_id: r.id, source: r.evaluation_type === 'TEST' ? 'OBJECTIVE' : 'LLM', objective_test_ids: testIds, semantic_scope_ids: scopes, semantic_scope_statement: statement };
  });
}

export function AggregationSettings({ assignment }: { assignment: Assignment }) {
  const { user, demo } = useSession();
  if (!canManageGrades(user, assignment)) return <Notice>Only the assignment owner or an administrator can approve grading mappings.</Notice>;
  if (demo) return <Notice>Sign in to approve real grading mappings. Demo mode does not create approvals.</Notice>;
  return <AggregationEditor assignment={assignment}/>;
}
function AggregationEditor({ assignment }: { assignment: Assignment }) {
  const root = assignmentPath(assignment.id);
  const path = `${root}/grade-aggregation-approvals/`;
  const rubrics = useResource<Rubric[]>(`${root}/rubrics/`);
  const tests = useResource<TestCase[]>(`${root}/tests/`);
  const history = useResource<Approval[]>(path);
  const action = useAction();
  const [error, setError] = useState<Error | null>(null);
  function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(null);
    try {
      const data = new FormData(event.currentTarget);
      if (data.get('confirmed') !== 'on') throw new Error('Confirm that the semantic scopes do not overlap.');
      const mappings = buildMappings(rubrics.data || [], tests.data || [], data);
      if (!mappings.length) throw new Error('Add rubric criteria first.');
      action.mutate({ path, body: { mappings, semantic_non_overlap_confirmed: true }, message: 'Grading configuration approved' });
    } catch (cause) { setError(cause as Error); }
  }
  return <div className="stack"><Section title="Final-grade mapping" subtitle="Approve which evidence contributes to each rubric criterion before finalizing grades.">
    <Notice>Review the suggested scopes and edit them as needed. TEST criteria share the complete approved test-suite score, applied once at their combined weight; they do not receive separate per-criterion test scores. Use LLM criteria for properties not measured by the test suite. Confirm that the criteria measure distinct properties. A changed mapping creates a new configuration version and requires fresh grading runs.</Notice>
    <ErrorBox error={rubrics.error || tests.error || history.error || error || action.error}/>
    {rubrics.isPending || tests.isPending || history.isPending ? <Loading/> : rubrics.data?.length ? <form className="stack" onSubmit={approve}>
      {rubrics.data.map(r => {
        const suggestion = suggestedMapping(r, history.data?.at(-1)?.mapping_snapshot.find(mapping => mapping.criterion_id === r.id));
        return <fieldset key={r.id} className="grade-mapping"><legend>{r.criterion} · {r.weight}%</legend><Badge value={r.evaluation_type}/><p className="muted">{r.evaluation_type === 'TEST' ? `${tests.data?.filter(t => t.status === 'APPROVED').length || 0} approved tests will be mapped.` : 'Uses criterion-level LLM evidence.'}</p><label>Scope identifiers, separated by commas<input name={`scope-${r.id}`} required defaultValue={suggestion.scopes}/></label><label>What this criterion measures<textarea name={`statement-${r.id}`} required maxLength={1000} rows={3} defaultValue={suggestion.statement}/></label></fieldset>;
      })}
      <label><input name="confirmed" type="checkbox" required/> I have reviewed these scopes and confirm that they do not overlap.</label>
      <button className="button primary" disabled={action.isPending || !!tests.error || rubrics.data.some(r => !['TEST', 'LLM'].includes(r.evaluation_type))}>Approve current configuration</button>
    </form> : <Empty title="Add rubric criteria first"/>}
  </Section><Section title="Approval history">{history.isPending ? <Loading/> : history.data?.length ? history.data.map(a => <article className="resource-row" key={a.id}><div><strong>Configuration {a.configuration_version}</strong><p>{date(a.approved_at)}</p><DataView value={a} title="Approved mapping and provenance"/></div></article>) : !history.error && <Empty title="No approved mappings yet"/>}</Section></div>;
}

export function GradeOutcome({ assignment, submissionId }: { assignment: Assignment; submissionId: string }) {
  const { user, demo } = useSession();
  if (demo) return <Notice>Final grades and release actions are available after signing in to the live workspace.</Notice>;
  if (user.role === 'STUDENT') return <StudentGrade assignmentId={assignment.id} submissionId={submissionId}/>;
  if (!canManageGrades(user, assignment)) return <Notice>Finalization and grade release are managed by the assignment owner or an administrator.</Notice>;
  return <FinalGradePanel assignmentId={assignment.id} submissionId={submissionId}/>;
}
function StudentGrade({ assignmentId, submissionId }: { assignmentId: string; submissionId: string }) {
  const query = useResource<ReleasedGrade>(`${submissionPath(assignmentId, submissionId)}/released-grade`);
  return <Section title="Released grade" action={<button className="button subtle" onClick={() => void query.refetch()}>Refresh</button>}>
    <ErrorBox error={isMissingGrade(query.error) ? null : query.error}/>
    {query.isPending ? <Loading/> : query.data ? <><div className="score-number">{Number(query.data.final_percentage).toFixed(2)}<small>%</small></div><p>{query.data.feedback}</p>{query.data.objective_summary && <p>{query.data.objective_summary.passed_tests} / {query.data.objective_summary.total_tests} tests passed. {query.data.objective_summary.summary}</p>}</> : isMissingGrade(query.error) && <Empty title="No released grade available">Your final result will appear here once it is released.</Empty>}
  </Section>;
}
function FinalGradePanel({ assignmentId, submissionId }: { assignmentId: string; submissionId: string }) {
  const path = `${submissionPath(assignmentId, submissionId)}/final-grade`;
  const query = useResource<FinalGrade>(`${path}/`, true, data => !data);
  const action = useAction();
  const workflowPath = `${submissionPath(assignmentId, submissionId)}/grading-workflow`;
  const workflow = useResource<GradeReadiness>(workflowPath, isMissingGrade(query.error), () => true);
  const blocker = workflow.data ? finalizationBlocker(workflow.data) : null;
  const refreshEngines = workflow.data ? evaluationsNeedingRefresh(workflow.data) : [];
  const selection = workflow.data ? finalGradeSelection(workflow.data) : null;
  const release = useResource<ReleaseReceipt>(`${path}/release`, !!query.data);
  const [preview, setPreview] = useState<FinalGradePreview | null>(null);
  const [confirmRelease, setConfirmRelease] = useState(false);
  return <Section title="Final grade approval and release" subtitle="Review the calculated grade, approve it, and release it to the student.">
    <ErrorBox error={isMissingGrade(query.error) ? null : query.error} retry={() => void query.refetch()}/><ErrorBox error={action.error}/>
    {query.isPending ? <Loading/> : query.data ? <>
      <div className="score-number">{Number(query.data.final_percentage).toFixed(2)}<small>%</small></div>
      <p>Approved {date(query.data.finalized_at)} · Configuration {query.data.configuration_version}</p>
      <DataView value={query.data} title="Final-grade evidence and component breakdown"/>
      <ErrorBox error={isMissingGrade(release.error) ? null : release.error} retry={() => void release.refetch()}/>
      {release.isPending ? <p className="muted">Checking release status…</p> : release.data ? <>
        <Notice>Released to the student {date(release.data.released_at)}.</Notice>
        <DataView value={release.data} title="Release receipt"/>
      </> : isMissingGrade(release.error) && <>
        <Notice>The final grade is approved and ready to release.</Notice>
        <button className="button primary" disabled={action.isPending} onClick={() => { action.reset(); setConfirmRelease(true); }}>Release to student</button>
      </>}
    </> : isMissingGrade(query.error) && <>
      <ErrorBox error={workflow.error} retry={() => void workflow.refetch()}/>
      {workflow.isPending ? <Loading/> : workflow.data && <>
        {blocker ? <Notice>{blocker}</Notice> : <Notice>Configuration {workflow.data.configuration_version} is approved and its required grading runs are complete. Review the calculated final grade and eligibility checks before approval.</Notice>}
        <div className="actions"><Link className="button" to={`/assignments/${assignmentId}/aggregation`}>{workflow.data.aggregation_approval ? 'Review approved mapping' : 'Review and approve mapping'}</Link><button className="button subtle" onClick={() => { void workflow.refetch(); void query.refetch(); }}>Refresh status</button></div>
        {workflow.data.engines.filter(engine => engine.required).map(engine => <div key={engine.engine}>
          <p><strong>{engine.engine === 'OBJECTIVE' ? 'Objective tests' : 'LLM rubric'}</strong>: {engine.latest_run ? <><Badge value={engine.latest_run.status}/> · Configuration {engine.latest_run.configuration_version}{engine.latest_run.configuration_version !== workflow.data!.configuration_version && ' (outdated)'}</> : 'Not evaluated yet'}</p>
          {refreshEngines.includes(engine) && <>
            <button className="button primary" disabled={action.isPending || !engine.can_queue} onClick={() => action.mutate({ path: `${workflowPath}/dispatch`, body: { engine: engine.engine }, message: 'Evaluation queued for the approved configuration' })}>Run {engine.engine === 'OBJECTIVE' ? 'objective tests' : 'LLM rubric'} for configuration {workflow.data!.configuration_version}</button>
            {!engine.can_queue && engine.blockers?.map(message => <p className="muted" key={message}>{message}</p>)}
          </>}
        </div>)}
        {workflow.data.engines.some(engine => ['QUEUED', 'RUNNING'].includes(engine.latest_run?.status || '')) && <Notice>Evaluations are in progress. This page updates automatically; you can safely leave and return.</Notice>}
        {selection && <button className="button primary" disabled={action.isPending || workflow.isFetching} onClick={() => action.mutate({ path: `${path}/preview`, body: selection }, { onSuccess: result => setPreview(result as FinalGradePreview) })}>Review and approve final grade</button>}
      </>}
    </>}
    {preview && <Modal title="Approve final grade" close={() => { if (!action.isPending) setPreview(null); }}>
      <div className="score-number">{Number(preview.final_percentage).toFixed(2)}<small>%</small></div>
      <dl className="facts">{preview.components.map(component => <Fragment key={component.source}>
        <dt>{component.source === 'OBJECTIVE' ? 'Objective execution' : 'LLM rubric'} · {component.rubric_weight}% weight</dt>
        <dd>{Number(component.weighted_contribution).toFixed(2)} marks</dd>
      </Fragment>)}</dl>
      <h3>Required checks passed</h3>
      <ul className="limitations">{preview.checks.map(check => <li key={check}>{check}</li>)}</ul>
      <p className="small muted">Approval records an immutable final grade for configuration {preview.configuration_version}. Release makes the approved result visible to the student.</p>
      <ErrorBox error={action.error}/>
      <div className="actions end">
        <button className="button" disabled={action.isPending} onClick={() => setPreview(null)}>Cancel</button>
        <button className="button primary" disabled={action.isPending} onClick={() => action.mutate({ path: `${path}/`, body: { objective_run_id: preview.objective_run_id, llm_run_id: preview.llm_run_id }, message: 'Final grade approved' }, { onSuccess: () => setPreview(null) })}>Approve final grade</button>
      </div>
    </Modal>}
    {confirmRelease && query.data && <Modal title="Release this grade to the student?" close={() => { if (!action.isPending) setConfirmRelease(false); }}><p>The student will be able to see their final grade of {query.data.final_percentage}% and the permitted feedback summary.</p><ErrorBox error={action.error}/><div className="actions"><button className="button" disabled={action.isPending} onClick={() => setConfirmRelease(false)}>Cancel</button><button className="button primary" disabled={action.isPending} onClick={() => action.mutate({ path: `${path}/release`, body: { final_grade_id: query.data!.id }, message: 'Grade released' }, { onSuccess: () => setConfirmRelease(false) })}>Confirm release</button></div></Modal>}
  </Section>;
}
