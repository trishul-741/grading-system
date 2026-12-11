import type { Criterion, GradingRun } from './types';
import { Notice } from './ui';

export const hybridWarning = 'HYBRID criteria can be saved, but LLM grading and reliability experiments do not support them. Use separate TEST and LLM criteria before queuing evaluations.';

export function EvidenceWarning({criterion}:{criterion:Criterion}) {
  return criterion.evidence_sufficient === false ? <Notice>Insufficient evidence for {criterion.name}. Review the source and rubric before relying on these marks.</Notice> : null;
}

export function RunWarnings({run}:{run:GradingRun}) {
  const indicators = Array.isArray(run.adversarial_indicators) ? run.adversarial_indicators : [];
  const retryAt = typeof run.next_attempt_at === 'string' ? run.next_attempt_at : null;
  return <>
    {run.status === 'QUEUED' && retryAt && <Notice>Waiting for provider availability. The next retry is scheduled for {new Date(retryAt).toLocaleString()}. Earlier request failures are retained in the run history.</Notice>}
    {run.status === 'FAILED' && run.failure_kind === 'PROVIDER' && <Notice>Provider requests could not complete within the retry budget. This run has no grading score.</Notice>}
    {indicators.length > 0 && <Notice>Potential adversarial content reported by the model. These indicators require human review and do not establish misconduct or automatically change grades.<ul>{indicators.map((item,i)=><li key={i}>{typeof item === 'string' ? item : JSON.stringify(item)}</li>)}</ul></Notice>}
  </>;
}

export function validateExperimentSelection(count:number,repetitions:number,boundaries?:number[]):string|null {
  if (count < 1 || count > 100) return 'Select between 1 and 100 submissions.';
  if (!Number.isInteger(repetitions) || repetitions < 1 || repetitions > 50) return 'Repetitions must be a whole number between 1 and 50.';
  if (count * repetitions > 1000) return 'Keep the planned run count at or below 1,000.';
  if (boundaries && (!boundaries.length || boundaries.length > 20 || boundaries.some((x,i)=>!Number.isFinite(x)||x<=0||x>=100||(i>0&&x<=boundaries[i-1])))) return 'Use at most 20 strictly increasing ordinal boundaries between 0 and 100.';
  return null;
}

export function primaryAgreementRows<T extends {included_in_primary_agreement?:boolean}>(rows:T[]):T[] {
  return rows.filter(row=>row.included_in_primary_agreement === true);
}

export function MetricTable({value}:{value:Record<string,unknown>}) {
  return <div className="table-scroll"><table><thead><tr><th>Measure</th><th>Result</th></tr></thead><tbody>{Object.entries(value).map(([key,item])=><tr key={key}><th scope="row">{key.replaceAll('_',' ')}</th><td>{item == null ? 'Unavailable' : typeof item === 'object' && !Array.isArray(item) ? <MetricTable value={item as Record<string,unknown>}/> : typeof item === 'number' ? Number.isInteger(item) ? String(item) : item.toFixed(4) : Array.isArray(item) ? item.map(String).join(', ') || 'None' : String(item)}</td></tr>)}</tbody></table></div>;
}
