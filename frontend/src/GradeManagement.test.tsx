import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { ApiError } from './api';
import { AggregationSettings, GradeOutcome, buildMappings, canManageGrades, evaluationsNeedingRefresh, finalGradeSelection, finalizationBlocker, isMissingGrade, suggestedMapping } from './GradeManagement';
import { EscalationReviews } from './EscalationReviews';
import { SessionContext } from './ui';
import type { Assignment, Rubric, TestCase, User } from './types';
const assignment = { id: 'assignment', created_by: 'owner' } as Assignment;
const user = (role: User['role'], id = 'owner') => ({ role, id }) as User;
const rubrics = [{ id: 'test', evaluation_type: 'TEST' }, { id: 'llm', evaluation_type: 'LLM' }] as Rubric[];
const tests = [{ id: 'approved', status: 'APPROVED' }, { id: 'draft', status: 'DRAFT' }] as TestCase[];
function form() { const d = new FormData(); for (const id of ['test', 'llm']) { d.set(`scope-${id}`, id); d.set(`statement-${id}`, `Measures ${id}`); } return d; }
describe('grade workflow contracts', () => {
  it('offers fresh evaluations after a mapping change without duplicating active jobs', () => {
    const workflow = { configuration_version: 21, aggregation_approval: { id: 'approval', configuration_version: 21 }, engines: [
      { engine: 'OBJECTIVE' as const, required: true, latest_run: { id: 'old', status: 'COMPLETED', configuration_version: 20 } },
      { engine: 'LLM' as const, required: true, latest_run: { id: 'active', status: 'RUNNING', configuration_version: 20 } },
    ] };
    expect(evaluationsNeedingRefresh(workflow).map(e => e.engine)).toEqual(['OBJECTIVE']);
    expect(finalGradeSelection(workflow)).toBeNull();
    expect(evaluationsNeedingRefresh({ ...workflow, aggregation_approval: null })).toEqual([]);
    workflow.engines[1].latest_run.status = 'FAILED';
    expect(evaluationsNeedingRefresh(workflow).map(e => e.engine)).toEqual(['OBJECTIVE', 'LLM']);
  });
  it('selects persisted current evidence again after a reload and never keeps stale run IDs', () => {
    const workflow = { configuration_version: 21, aggregation_approval: { id: 'approval', configuration_version: 21 }, engines: [
      { engine: 'OBJECTIVE' as const, required: true, latest_run: { id: 'current-objective', status: 'COMPLETED', configuration_version: 21 } },
      { engine: 'LLM' as const, required: true, latest_run: { id: 'current-llm', status: 'COMPLETED', configuration_version: 21 } },
    ] };
    expect(finalGradeSelection(JSON.parse(JSON.stringify(workflow)))).toEqual({ objective_run_id: 'current-objective', llm_run_id: 'current-llm' });
    expect(evaluationsNeedingRefresh(workflow)).toEqual([]);
    workflow.engines[0].required = false;
    expect(finalGradeSelection(workflow)).toEqual({ objective_run_id: null, llm_run_id: 'current-llm' });
  });
  it('requires the current approval before offering finalization', () => {
    expect(finalizationBlocker({ configuration_version: 11, aggregation_approval: null, engines: [] })).toContain('Approve');
    expect(finalizationBlocker({ configuration_version: 11, aggregation_approval: { id: 'approval', configuration_version: 10 }, engines: [] })).toContain('Approve');
  });
  it('requires completed runs from the approved configuration', () => {
    const workflow = { configuration_version: 12, aggregation_approval: { id: 'approval', configuration_version: 12 }, engines: [{ engine: 'LLM' as const, required: true, latest_run: { id: 'run', status: 'COMPLETED', configuration_version: 11 } }] };
    expect(finalizationBlocker(workflow)).toContain('again for approved configuration 12');
    workflow.engines[0].latest_run.configuration_version = 12;
    workflow.engines[0].latest_run.status = 'RUNNING';
    expect(finalizationBlocker(workflow)).toContain('Complete');
    workflow.engines[0].latest_run.status = 'COMPLETED';
    expect(finalizationBlocker(workflow)).toBeNull();
  });
  it('checks only required engines and rejects an empty grading configuration', () => {
    const workflow = { configuration_version: 12, aggregation_approval: { id: 'approval', configuration_version: 12 }, engines: [{ engine: 'OBJECTIVE' as const, required: false, latest_run: null }] };
    expect(finalizationBlocker(workflow)).toContain('Configure');
    expect(finalizationBlocker({ ...workflow, engines: [...workflow.engines, { engine: 'LLM', required: true, latest_run: { id: 'run', status: 'COMPLETED', configuration_version: 12 } }] })).toBeNull();
  });
  it('suggests editable unique scope identifiers from the rubric', () => {
    const rubric = { id: '12345678-abcd', criterion: 'Time complexity', description: 'Assess overall time complexity.' } as Rubric;
    expect(suggestedMapping(rubric)).toEqual({ scopes: 'time-complexity-12345678', statement: rubric.description });
    expect(suggestedMapping({ ...rubric, id: '87654321-abcd' }).scopes).not.toBe(suggestedMapping(rubric).scopes);
    expect(suggestedMapping(rubric, { criterion_id: rubric.id, source: 'LLM', objective_test_ids: [], semantic_scope_ids: ['reviewed-scope'], semantic_scope_statement: 'Reviewed statement' })).toEqual({ scopes: 'reviewed-scope', statement: 'Reviewed statement' });
  });
  it('maps only approved tests, all of them, to TEST criteria', () => {
    const mappings = buildMappings(rubrics, [...tests, { id: 'second', status: 'APPROVED' } as TestCase], form());
    expect(mappings[0].source).toBe('OBJECTIVE');
    expect(mappings[0].objective_test_ids).toEqual(['approved', 'second']);
    expect(mappings[1].objective_test_ids).toEqual([]);
    expect(mappings[1].source).toBe('LLM');
  });
  it('rejects duplicated semantic scopes regardless of case', () => {
    const d = form(); d.set('scope-llm', ' TEST ');
    expect(() => buildMappings(rubrics, tests, d)).toThrow('unique');
  });
  it('rejects unsupported hybrid and missing objective evidence', () => {
    expect(() => buildMappings([{ ...rubrics[0], evaluation_type: 'HYBRID' }], tests, form())).toThrow('HYBRID');
    expect(() => buildMappings(rubrics, [], form())).toThrow('Approve');
  });
  it('maps multiple TEST criteria to the shared complete suite', () => {
    const data = form();
    data.set('scope-second', 'boundary-behavior');
    data.set('statement-second', 'Boundary behavior checked by the suite');
    const mappings = buildMappings([rubrics[0], { ...rubrics[0], id: 'second' }], tests, data);
    expect(mappings).toHaveLength(2);
    expect(mappings.every(m => m.source === 'OBJECTIVE')).toBe(true);
    expect(mappings[1].objective_test_ids).toEqual(mappings[0].objective_test_ids);
  });
  it('rejects blank scope statements and too many scopes', () => {
    const d = form(); d.set('statement-test', '  ');
    expect(() => buildMappings(rubrics, tests, d)).toThrow('statement');
    d.set('statement-test', 'Valid'); d.set('scope-test', Array.from({ length: 17 }, (_, i) => `s${i}`).join(','));
    expect(() => buildMappings(rubrics, tests, d)).toThrow('1–16');
  });
  it('limits management to administrators and the owning instructor', () => {
    expect(canManageGrades(user('ADMIN', 'other'), assignment)).toBe(true);
    expect(canManageGrades(user('INSTRUCTOR'), assignment)).toBe(true);
    for (const u of [user('TA'), user('STUDENT'), user('INSTRUCTOR', 'other')]) expect(canManageGrades(u, assignment)).toBe(false);
  });
  it('does not hide provider, authentication, or database errors as missing grades', () => {
    expect(isMissingGrade(new ApiError(404, 'Missing'))).toBe(true);
    for (const status of [401, 403, 402, 409, 503]) expect(isMissingGrade(new ApiError(status, 'Failure'))).toBe(false);
  });
  it('blocks unauthorized panels before making data queries', () => {
    const html = renderToStaticMarkup(<SessionContext.Provider value={{ user: user('STUDENT'), demo: false, logout() {} }}><AggregationSettings assignment={assignment}/><EscalationReviews assignment={assignment}/></SessionContext.Provider>);
    expect(html).toContain('owner or an administrator');
    expect(html).toContain('staff only');
    expect(html).not.toContain('<form');
  });
  it('keeps demo outcomes explicitly separate from live grades', () => {
    const html = renderToStaticMarkup(<SessionContext.Provider value={{ user: user('ADMIN'), demo: true, logout() {} }}><GradeOutcome assignment={assignment} submissionId="submission"/></SessionContext.Provider>);
    expect(html).toContain('signing in');
    expect(html).not.toContain('Confirm release');
  });
});
