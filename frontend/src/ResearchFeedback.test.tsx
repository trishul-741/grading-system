import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { EvidenceWarning, MetricTable, primaryAgreementRows, RunWarnings, validateExperimentSelection } from './ResearchFeedback';
import type { GradingRun } from './types';

describe('research result safeguards',()=>{
  it('enforces submission, repetition, and combined run limits',()=>{
    expect(validateExperimentSelection(101,1)).toMatch('100 submissions');
    expect(validateExperimentSelection(100,11)).toMatch('1,000');
    expect(validateExperimentSelection(1,1.5)).toMatch('whole number');
    expect(validateExperimentSelection(100,10)).toBeNull();
    expect(validateExperimentSelection(0,1)).not.toBeNull();
  });
  it('enforces boundary limits, order, and finite interior values',()=>{
    for(const values of [Array.from({length:21},(_,i)=>i+1),[40,40],[80,20],[0,50],[50,100],[NaN]])
      expect(validateExperimentSelection(1,1,values)).not.toBeNull();
    expect(validateExperimentSelection(1,1,[40,60,80])).toBeNull();
  });
  it('excludes variants and unknown scope without dropping missing-score primary entries',()=>{
    const rows=[{included_in_primary_agreement:true,score:null},{included_in_primary_agreement:false,score:100},{score:90}];
    expect(primaryAgreementRows(rows)).toEqual([rows[0]]);
  });
  it('shows insufficient evidence only when explicitly reported',()=>{
    expect(renderToStaticMarkup(<EvidenceWarning criterion={{name:'Quality',max_marks:10,evidence_sufficient:false}}/>)).toContain('Insufficient evidence');
    expect(renderToStaticMarkup(<EvidenceWarning criterion={{name:'Quality',max_marks:10}}/>)).toBe('');
  });
  it('renders indicators as escaped observations requiring review',()=>{
    const run={adversarial_indicators:['<script>alert(1)</script>']} as unknown as GradingRun;
    const html=renderToStaticMarkup(<RunWarnings run={run}/>);
    expect(html).toContain('do not establish misconduct');
    expect(html).toContain('&lt;script&gt;');
    expect(html).not.toContain('<script>');
  });
  it('distinguishes unavailable measurements from measured zero',()=>{
    const html=renderToStaticMarkup(<MetricTable value={{mae:null,rmse:0,icc:{value:null,reason:'Too few pairs'}}}/>);
    expect(html).toContain('Unavailable');
    expect(html).toContain('<td>0</td>');
    expect(html).toContain('Too few pairs');
  });
  it('shows deferred provider retries and distinguishes exhausted provider requests',()=>{
    const pending = {status:'QUEUED',next_attempt_at:'2026-12-11T10:00:00Z'} as unknown as GradingRun;
    expect(renderToStaticMarkup(<RunWarnings run={pending}/>)).toContain('next retry is scheduled');
    const failed = {status:'FAILED',failure_kind:'PROVIDER'} as unknown as GradingRun;
    expect(renderToStaticMarkup(<RunWarnings run={failed}/>)).toContain('no grading score');
    const completed = {...pending,status:'COMPLETED'};
    expect(renderToStaticMarkup(<RunWarnings run={completed}/>)).toBe('');
  });
});
