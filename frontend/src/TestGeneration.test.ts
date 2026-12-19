import { describe, expect, it } from 'vitest';
import { pendingGeneratedTests } from './TestGeneration';
import type { TestCase } from './types';

describe('generated test approval queue', () => {
  it('offers only validated LLM cases for instructor approval', () => {
    const sample = { id: 'a', input: '1', expected_output: '1', visibility: 'HIDDEN', source: 'LLM', category: 'NORMAL', status: 'VALIDATED' };
    const tests: TestCase[] = [
      sample,
      { ...sample, id: 'b', status: 'APPROVED' },
      { ...sample, id: 'c', status: 'REJECTED' },
      { ...sample, id: 'd', source: 'INSTRUCTOR' },
    ];
    expect(pendingGeneratedTests(tests).map(test => test.id)).toEqual(['a']);
  });
});
