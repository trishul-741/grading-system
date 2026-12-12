import { useState } from 'react';
import { Link } from 'react-router-dom';
import { assignmentPath, uuidPattern } from './api';
import { canManageGrades } from './GradeManagement';
import { Badge, DataView, Empty, ErrorBox, Loading, Notice, ResourceForm, Section, date, pretty, useAction, useResource, useSession } from './ui';
import type { Assignment } from './types';

interface ReviewCase { id: string; submission_id: string; review_state: string; assigned_reviewer_id: string | null; evidence_outcome: string; reason_codes: string[]; created_at: string; review_submission?: { outcome: string; rationale: string } | null }
interface AuditEntry { id: string; sequence: number; event_type: string; actor_id: string; created_at: string }
export function EscalationReviews({ assignment }: { assignment: Assignment }) {
  const { user, demo } = useSession();
  if (user.role === 'STUDENT') return <Notice>Human review cases are available to staff only.</Notice>;
  if (demo) return <Notice>Sign in to view live escalation cases and their audit history.</Notice>;
  return <CaseList assignment={assignment}/>;
}
function CaseList({ assignment }: { assignment: Assignment }) {
  const path = `${assignmentPath(assignment.id)}/escalation-cases`;
  const query = useResource<ReviewCase[]>(path);
  const [selected, setSelected] = useState<string | null>(null);
  return <div className="stack"><Section title="Human review queue" subtitle="Review evidence concerns raised by the backend. A case is not a finding of misconduct." action={<button className="button subtle" onClick={() => void query.refetch()}>Refresh</button>}><ErrorBox error={query.error}/>{query.isPending ? <Loading/> : query.data?.length ? <div className="resource-list">{query.data.map(c => <article className="resource-row" key={c.id}><div className="row-main"><Badge value={c.review_state}/><h3>{pretty(c.evidence_outcome)}</h3><p>{c.reason_codes.map(pretty).join(' · ')}</p><p className="small muted">{date(c.created_at)}</p><Link to={`/submission/${assignment.id}/${c.submission_id}`}>View submission</Link></div><button className="button subtle" aria-pressed={selected === c.id} onClick={() => setSelected(c.id)}>Open review</button></article>)}</div> : !query.error && <Empty title="No escalation cases">Cases appear when the backend records evidence requiring human review.</Empty>}</Section>{selected && <CaseDetail key={selected} assignment={assignment} path={`${path}/${selected}`}/>}</div>;
}
function CaseDetail({ assignment, path }: { assignment: Assignment; path: string }) {
  const { user } = useSession();
  const query = useResource<ReviewCase>(path);
  const audit = useResource<AuditEntry[]>(`${path}/audit`);
  const action = useAction();
  const manager = canManageGrades(user, assignment);
  const c = query.data;
  const mine = manager && c?.assigned_reviewer_id === user.id;
  const transition = (step: string) => action.mutate({ path: `${path}/${step}`, message: 'Review updated' });
  return <Section title="Review details"><ErrorBox error={query.error || action.error}/>{query.isPending ? <Loading/> : c && <><Badge value={c.review_state}/><p>Assigned reviewer: {c.assigned_reviewer_id || 'Not assigned'}</p><DataView value={c} title="Selected evidence and review record"/>
    {manager && c.review_state === 'OPEN' && <ResourceForm fields={[{ name: 'reviewer_id', label: 'Reviewer UUID', required: true, pattern: uuidPattern, hint: 'Choose an eligible administrator or assignment-owning instructor. TA accounts cannot perform review transitions.' }]} label="Assign reviewer" busy={action.isPending} submit={body => action.mutate({ path: `${path}/assignment`, body, message: 'Reviewer assigned' })}/>}
    {mine && c.review_state === 'ASSIGNED' && <button className="button primary" disabled={action.isPending} onClick={() => transition('start')}>Start review</button>}
    {mine && c.review_state === 'IN_REVIEW' && <ResourceForm fields={[{ name: 'outcome', label: 'Evidence decision', type: 'select', options: ['INCONCLUSIVE', 'EVIDENCE_SUFFICIENT', 'EVIDENCE_INSUFFICIENT'] }, { name: 'rationale', label: 'Review rationale', type: 'textarea', required: true, maxLength: 4000 }]} label="Submit review decision" busy={action.isPending} submit={body => action.mutate({ path: `${path}/review`, body, message: 'Review decision recorded' })}/>}
    {c.review_submission && <><h3>{pretty(c.review_submission.outcome)}</h3><p className="prose">{c.review_submission.rationale}</p></>}
    {manager && c.review_state === 'REVIEW_SUBMITTED' && <button className="button primary" disabled={action.isPending} onClick={() => transition('resolve')}>Resolve reviewed case</button>}
    {!manager && <Notice>You can inspect this case. Review transitions require assignment-management access.</Notice>}
    <h3>Audit history</h3><ErrorBox error={audit.error}/>{audit.isPending ? <Loading/> : audit.data?.map(entry => <div className="resource-row" key={entry.id}><div><strong>{entry.sequence}. {pretty(entry.event_type)}</strong><p>{date(entry.created_at)} · Actor {entry.actor_id}</p></div></div>)}
  </>}</Section>;
}
