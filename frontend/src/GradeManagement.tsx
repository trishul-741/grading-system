import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, assignmentPath, submissionPath, uuidPattern } from './api';
import { Badge, DataView, Empty, ErrorBox, Loading, Modal, Notice, ResourceForm, Section, date, useAction, useResource, useSession } from './ui';
import type { Assignment, Rubric, TestCase, User } from './types';

export const canManageGrades = (user: User, assignment: Assignment) => user.role === 'ADMIN' || user.role === 'INSTRUCTOR' && assignment.created_by === user.id;
export const isMissingGrade = (error: unknown) => error instanceof ApiError && error.status === 404;
interface Mapping { criterion_id: string; source: 'OBJECTIVE' | 'LLM'; objective_test_ids: string[]; semantic_scope_ids: string[]; semantic_scope_statement: string }
interface Approval { id: string; configuration_version: number; approved_at: string; mapping_snapshot: Mapping[] }
interface FinalGrade { id: string; final_percentage: string | number; finalized_at: string; configuration_version: number; component_breakdown: Record<string, unknown>[] }
interface ReleasedGrade { final_percentage: string | number; feedback: string; objective_summary: null | { passed_tests: number; total_tests: number; summary: string } }

export function buildMappings(rubrics: Rubric[], tests: TestCase[], data: FormData): Mapping[] {
  if (rubrics.filter(r => r.evaluation_type === 'TEST').length > 1) throw new Error('At most one TEST criterion is supported for final-grade aggregation.');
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
    <Notice>TEST criteria use the complete approved test suite. LLM criteria use rubric evidence. Scope identifiers must be unique; confirm that the actual meanings do not overlap. Configuration changes can invalidate earlier approvals.</Notice>
    <ErrorBox error={rubrics.error || tests.error || history.error || error || action.error}/>
    {rubrics.isPending || tests.isPending ? <Loading/> : rubrics.data?.length ? <form className="stack" onSubmit={approve}>
      {rubrics.data.map(r => <fieldset key={r.id} className="grade-mapping"><legend>{r.criterion} · {r.weight}%</legend><Badge value={r.evaluation_type}/><p className="muted">{r.evaluation_type === 'TEST' ? `${tests.data?.filter(t => t.status === 'APPROVED').length || 0} approved tests will be mapped.` : 'Uses criterion-level LLM evidence.'}</p><label>Scope identifiers, separated by commas<input name={`scope-${r.id}`} required placeholder="e.g. algorithm-correctness"/></label><label>What this criterion measures<textarea name={`statement-${r.id}`} required maxLength={1000} rows={3}/></label></fieldset>)}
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
  const query = useResource<FinalGrade>(`${path}/`);
  const action = useAction();
  const [confirm, setConfirm] = useState(false);
  const [release, setRelease] = useState<unknown>(null);
  return <Section title="Final grade and release" subtitle="Evaluation results remain separate until a manager finalizes and explicitly releases the grade.">
    <ErrorBox error={isMissingGrade(query.error) ? null : query.error} retry={() => void query.refetch()}/><ErrorBox error={action.error}/>
    {query.isPending ? <Loading/> : query.data ? <><div className="score-number">{Number(query.data.final_percentage).toFixed(2)}<small>%</small></div><p>Finalized {date(query.data.finalized_at)} · Configuration {query.data.configuration_version}</p><DataView value={query.data} title="Final-grade evidence and component breakdown"/><button className="button primary" disabled={action.isPending} onClick={() => { action.reset(); setConfirm(true); }}>Release to student</button><p className="muted small">Finalized does not mean released. Release status is only confirmed here after a successful release request.</p>{release != null && <><Notice>Grade release confirmed by the server.</Notice><DataView value={release} title="Release receipt"/></>}</> : isMissingGrade(query.error) && <><Link to={`/assignments/${assignmentId}/aggregation`}>Review aggregation approval</Link><Notice>Supply the run IDs required by the approved rubric. Leave a source empty only when that source is not required. Finalization creates an immutable grade.</Notice><ResourceForm fields={[{ name: 'objective_run_id', label: 'Objective run UUID', pattern: uuidPattern }, { name: 'llm_run_id', label: 'LLM run UUID', pattern: uuidPattern }]} label="Finalize grade" busy={action.isPending} submit={body => action.mutate({ path: `${path}/`, body, message: 'Grade finalized' })}/></>}
    {confirm && query.data && <Modal title="Release this grade to the student?" close={() => { if (!action.isPending) setConfirm(false); }}><p>The student will be able to see their final grade of {query.data.final_percentage}% and the permitted feedback summary.</p><ErrorBox error={action.error}/><div className="actions"><button className="button" disabled={action.isPending} onClick={() => setConfirm(false)}>Cancel</button><button className="button primary" disabled={action.isPending} onClick={() => action.mutate({ path: `${path}/release`, body: { final_grade_id: query.data!.id }, message: 'Grade released' }, { onSuccess: receipt => { setRelease(receipt); setConfirm(false); } })}>Confirm release</button></div></Modal>}
  </Section>;
}
