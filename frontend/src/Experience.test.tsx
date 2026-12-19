import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { EvidenceLink, GradingPipeline, RubricBreakdown } from './Experience';
import type { GradingRun } from './types';

describe('truthful evaluation visuals',()=>{
  it.each(['FAILED','INCOMPLETE','CANCELLED'])('does not show successful steps for %s',status=>{
    const html=renderToStaticMarkup(<GradingPipeline status={status} kind="objective"/>);
    expect(html).not.toContain('class="done');
    expect(html).toContain('no completed evaluation');
    expect(html).not.toContain('Compiling');
  });
  it('marks only the current queued stage and does not invent percentage progress',()=>{
    const html=renderToStaticMarkup(<GradingPipeline status="QUEUED" kind="llm"/>);
    expect(html.match(/aria-current="step"/g)).toHaveLength(1);
    expect(html).toContain('Waiting for an available worker');
    expect(html).not.toContain('%');
  });
  it('keeps missing criterion marks unavailable instead of converting them to zero',()=>{
    const run={results:[{id:'r',name:'Quality',max_marks:5,awarded_marks:null}]} as unknown as GradingRun;
    const html=renderToStaticMarkup(<RubricBreakdown run={run}/>);
    expect(html).toContain('Unavailable');
    expect(html).not.toContain('role="meter"');
  });
  it('does not offer a source link for invalid evidence ranges',()=>{
    for(const e of [{line_start:0,line_end:2},{line_start:4,line_end:2},{line_start:'8',line_end:12},{}]){
      expect(renderToStaticMarkup(<EvidenceLink e={e} onSelect={()=>{}}/>)).toBe('');
    }
  });
});
