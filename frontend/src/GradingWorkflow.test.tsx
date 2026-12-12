import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { GradingWorkflow } from './GradingWorkflow';
import { SessionContext } from './ui';
import type { User } from './types';

describe('workflow visibility', () => {
  it.each([{ role: 'STUDENT', demo: false }, { role: 'INSTRUCTOR', demo: true }])('does not mount live workflow queries for $role demo=$demo', ({ role, demo }) => {
    const html = renderToStaticMarkup(<SessionContext.Provider value={{ user: { id: 'test', role } as User, demo, logout() {} }}><GradingWorkflow assignmentId="a" submissionId="s" onOpenRun={() => { throw new Error('Unexpected dispatch'); }}/></SessionContext.Provider>);
    expect(html).toBe('');
  });
});
