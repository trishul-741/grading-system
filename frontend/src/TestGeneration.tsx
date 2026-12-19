import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError, assignmentPath } from './api';
import { Badge, DataView, ErrorBox, Loading, Modal, Notice, Section, date, useAction, useResource, useSession } from './ui';
import type { Assignment, TestCase } from './types';

interface GenerationJob {
  id: string;
  status: string;
  generated_test_ids: string[];
  skipped_duplicates: number;
  attempt_count: number;
  error_message: string | null;
  next_attempt_at: string | null;
}

export function pendingGeneratedTests(tests: TestCase[] | undefined): TestCase[] {
  return tests?.filter(test => test.source === 'LLM' && test.status === 'VALIDATED') ?? [];
}

export function TestGeneration({ assignment }: { assignment: Assignment }) {
  const { demo } = useSession();
  if (demo) return <Notice>Sign in to generate test cases using your reference solution.</Notice>;
  return <LiveTestGeneration assignment={assignment}/>;
}

function LiveTestGeneration({ assignment }: { assignment: Assignment }) {
  const root = assignmentPath(assignment.id);
  const path = `${root}/test-generation/`;
  const jobs = useResource<GenerationJob[]>(path, true, data => !!data?.some(job => ['QUEUED', 'RUNNING'].includes(job.status)));
  const tests = useResource<TestCase[]>(`${root}/tests/`);
  const review = useAction();
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const completed = jobs.data?.filter(job => job.status === 'COMPLETED').map(job => job.id).join(',');
  useEffect(() => {
    if (completed) void client.invalidateQueries({ queryKey: [`${root}/tests/`] });
  }, [client, completed, root]);
  const latest = jobs.data?.[0];
  const active = jobs.data?.some(job => ['QUEUED', 'RUNNING'].includes(job.status));
  const pending = pendingGeneratedTests(tests.data);
  const supported = assignment.language === 'CPP';
  return <>
    <Section title="Generate tests with LLM" subtitle="Uses your instructor reference solution and the configured hosted model."
      action={<button className="button primary" disabled={!supported || !!active || jobs.isPending || !!jobs.error} onClick={() => setOpen(true)}>Generate test cases</button>}>
      <ErrorBox error={jobs.error} retry={() => void jobs.refetch()}/>
      {!supported && <Notice>Reference execution for generated tests currently supports C++ assignments.</Notice>}
      {latest ? <>
        <div className="actions"><Badge value={latest.status}/><span className="muted small">{latest.attempt_count} provider attempts</span></div>
        {latest.status === 'COMPLETED' ? <Notice>{latest.generated_test_ids.length} tests were generated. {latest.skipped_duplicates > 0 && `${latest.skipped_duplicates} duplicate inputs were skipped. `}Expected outputs were computed by executing the reference solution. Check each input against the assignment constraints before approving it in the library below.</Notice>
          : latest.error_message ? <Notice>{latest.error_message}{latest.next_attempt_at && ` Next attempt ${date(latest.next_attempt_at)}.`}</Notice>
          : <p className="muted">{latest.status === 'QUEUED' ? 'Waiting for the test-generation worker and provider availability.' : 'Generating inputs and checking the reference solution.'}</p>}
        <DataView value={latest} title="Generation details"/>
      </> : !jobs.error && <p className="muted">Generate additional inputs, check their expected outputs with your reference solution, and review them before approval.</p>}
    </Section>
    <Section title={`Awaiting instructor approval (${pending.length})`} subtitle="Generated cases stay out of objective grading until you approve them.">
      <ErrorBox error={tests.error} retry={() => void tests.refetch()}/>
      <ErrorBox error={review.error}/>
      <Notice>Reference execution produced the expected output, but it cannot prove that an input follows every problem constraint. Review the input against the assignment before approving.</Notice>
      {tests.isPending ? <Loading/> : pending.length ? <div className="resource-list">{pending.map((test, index) => <article className="resource-row" key={test.id}>
        <div className="row-number">{String(index + 1).padStart(2, '0')}</div>
        <div className="row-main">
          <h3>{test.category.toLowerCase()} test</h3>
          <div className="actions"><Badge value={test.status}/><span className="pill">{test.visibility.toLowerCase()}</span></div>
          <div className="sample-grid"><div><small>INPUT</small><pre>{test.input}</pre></div><div><small>EXPECTED OUTPUT</small><pre>{test.expected_output}</pre></div></div>
        </div>
        <div className="row-actions">
          <button className="button subtle" disabled={review.isPending} onClick={() => review.mutate({ path: `${root}/tests/${test.id}/approve`, message: 'Generated test approved' })}>Approve</button>
          <button className="text-button" disabled={review.isPending} onClick={() => review.mutate({ path: `${root}/tests/${test.id}/reject`, message: 'Generated test rejected' })}>Reject</button>
        </div>
      </article>)}</div> : !tests.error && <p className="muted">No generated tests need review.</p>}
    </Section>
    {open && <GenerationForm root={root} path={path} close={() => setOpen(false)}/>}
  </>;
}

function GenerationForm({ root, path, close }: { root: string; path: string; close: () => void }) {
  const reference = useResource<{ id: string; source_code: string }>(`${root}/reference-solution/`);
  const action = useAction();
  const [formError, setFormError] = useState('');
  const requestId = useRef(crypto.randomUUID());
  const missing = reference.error instanceof ApiError && reference.error.status === 404;
  function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const categories = fields.getAll('category');
    if (categories.length === 0) {
      setFormError('Select at least one test category.');
      return;
    }
    setFormError('');
    action.mutate({ path, body: {
      request_id: requestId.current,
      count: Number(fields.get('count')),
      categories,
      instructions: String(fields.get('instructions') || ''),
    }, message: 'Test generation queued' }, { onSuccess: close });
  }
  return <Modal title="Generate additional test cases" close={() => { if (!action.isPending) close(); }}>
    <ErrorBox error={missing ? null : reference.error}/><ErrorBox error={action.error}/>
    <ErrorBox error={formError ? new Error(formError) : null}/>
    {reference.isPending ? <Loading/> : missing ? <Notice>Add an instructor reference solution in the <Link to={`${root}/reference`}>Reference tab</Link> before generating tests.</Notice> : reference.data && <form className="stack" onSubmit={generate}>
      <Notice>The LLM proposes inputs using the problem statement, constraints, and reference code. Your reference solution must be a complete C++ program that reads standard input and prints standard output. The worker runs it to calculate expected outputs. Review each input against the assignment constraints before approval.</Notice>
      <label>Number of test cases<input name="count" type="number" min={1} max={10} required defaultValue={5}/></label>
      <fieldset className="grade-mapping"><legend>Test categories</legend><div className="actions">{['NORMAL', 'EDGE', 'BOUNDARY', 'STRESS', 'ADVERSARIAL'].map(category => <label key={category}><input type="checkbox" name="category" value={category} defaultChecked={['NORMAL', 'EDGE', 'BOUNDARY'].includes(category)}/>{category.toLowerCase()}</label>)}</div></fieldset>
      <label>Additional instructions<textarea name="instructions" rows={3} maxLength={2000} placeholder="For example, cover zeros, negative values, and the smallest allowed array."/></label>
      <div className="actions end"><button type="button" className="button" disabled={action.isPending} onClick={close}>Cancel</button><button className="button primary" disabled={action.isPending}>Queue test generation</button></div>
    </form>}
  </Modal>;
}
