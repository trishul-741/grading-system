import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { ApiError } from './api';
import { AggregationSettings, GradeOutcome, buildMappings, canManageGrades, isMissingGrade } from './GradeManagement';
import { EscalationReviews } from './EscalationReviews';
import { SessionContext } from './ui';
import type { Assignment, Rubric, TestCase, User } from './types';
const assignment = { id: 'assignment', created_by: 'owner' } as Assignment;
const user = (role: User['role'], id = 'owner') => ({ role, id }) as User;
const rubrics = [{ id: 'test', evaluation_type: 'TEST' }, { id: 'llm', evaluation_type: 'LLM' }] as Rubric[];
const tests = [{ id: 'approved', status: 'APPROVED' }, { id: 'draft', status: 'DRAFT' }] as TestCase[];
function form() { const d = new FormData(); for (const id of ['test', 'llm']) { d.set(`scope-${id}`, id); d.set(`statement-${id}`, `Measures ${id}`); } return d; }
describe('grade workflow contracts', () => {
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
    expect(() => buildMappings([rubrics[0], { ...rubrics[0], id: 'second' }], tests, form())).toThrow('At most one TEST');
    expect(() => buildMappings([{ ...rubrics[0], evaluation_type: 'HYBRID' }], tests, form())).toThrow('HYBRID');
    expect(() => buildMappings(rubrics, [], form())).toThrow('Approve');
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
