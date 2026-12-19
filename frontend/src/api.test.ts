import { afterEach, describe, expect, it, vi } from 'vitest';
import { activeRun, ApiError, errorMessage, request, setDemo, setToken } from './api';
afterEach(()=>{setToken(null);setDemo(null);vi.unstubAllGlobals();vi.restoreAllMocks();vi.useRealTimers();});
describe('API transport',()=>{
  it('does not let an old request invalidate a newer login',async()=>{
    let finish!: (response: Response)=>void;
    vi.stubGlobal('fetch',vi.fn().mockImplementation(()=>new Promise<Response>(resolve=>{finish=resolve;})));
    const dispatchEvent=vi.fn();vi.stubGlobal('window',{dispatchEvent});
    setToken('old-session');const pending=request('/auth/me');
    setToken('new-session');finish(new Response(JSON.stringify({detail:'Expired'}),{status:401}));
    await expect(pending).rejects.toMatchObject({status:401});
    expect(dispatchEvent).not.toHaveBeenCalled();
    const fetch=vi.fn().mockResolvedValue(new Response('{}'));vi.stubGlobal('fetch',fetch);
    await request('/auth/me');expect(fetch.mock.calls[0][1].headers.Authorization).toBe('Bearer new-session');
  });
  it('does not invalidate a session during a temporary backend outage',async()=>{
    const dispatchEvent=vi.fn();vi.stubGlobal('window',{dispatchEvent});
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('{}',{status:503})));
    setToken('valid-session');await expect(request('/auth/me')).rejects.toMatchObject({status:503});
    expect(dispatchEvent).not.toHaveBeenCalled();
  });
  it('uses Bearer identity and JSON payload, without supplied user identity',async()=>{const fetch=vi.fn().mockResolvedValue(new Response(JSON.stringify({id:'record'}),{status:201,headers:{'Content-Type':'application/json'}}));vi.stubGlobal('fetch',fetch);setToken('test-only-token');await request('/assignments/a/submissions/','POST',{language:'CPP',source_code:'int main() {}'});expect(fetch).toHaveBeenCalledWith('/api/assignments/a/submissions/',expect.objectContaining({method:'POST',headers:{Authorization:'Bearer test-only-token','Content-Type':'application/json'},body:JSON.stringify({language:'CPP',source_code:'int main() {}'}),cache:'no-store'}));});
  it('accepts empty 204 deletion responses',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(null,{status:204})));await expect(request('/record','DELETE')).resolves.toBeUndefined();});
  it('keeps human-readable field errors from safe FastAPI validation',()=>{expect(errorMessage([{loc:['body','criteria',0,'awarded_marks'],msg:'Must be positive',type:'value_error'}])).toBe('criteria → 0 → awarded_marks: Must be positive');});
  it('clears expired identity and emits a session event on 401',async()=>{const dispatchEvent=vi.fn();vi.stubGlobal('window',{dispatchEvent});vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response(JSON.stringify({detail:'Session expired'}),{status:401})));setToken('expired');await expect(request('/auth/me')).rejects.toMatchObject({status:401});expect(dispatchEvent).toHaveBeenCalledOnce();});
  it('does not retry a conflict or hide the server reason',async()=>{const fetch=vi.fn().mockResolvedValue(new Response(JSON.stringify({detail:'A grading run is already active'}),{status:409}));vi.stubGlobal('fetch',fetch);await expect(request('/grade','POST',{})).rejects.toThrow('A grading run is already active');expect(fetch).toHaveBeenCalledOnce();});
  it('preserves request cancellation',async()=>{vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new DOMException('Aborted','AbortError')));await expect(request('/record')).rejects.toMatchObject({name:'AbortError'});});
  it('returns authenticated HTML reports as text',async()=>{vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('<h1>Report</h1>',{headers:{'Content-Type':'text/html; charset=utf-8'}})));await expect(request('/report')).resolves.toBe('<h1>Report</h1>');});
  it('expires sessions on the server-provided TTL',()=>{vi.useFakeTimers();const dispatchEvent=vi.fn();vi.stubGlobal('window',{dispatchEvent});setToken('short-lived',15);vi.advanceTimersByTime(15000);expect(dispatchEvent).toHaveBeenCalledOnce();});
  it('never sends mutations in preview mode',async()=>{const fetch=vi.fn();vi.stubGlobal('fetch',fetch);setDemo('INSTRUCTOR');await expect(request('/assignments/','POST',{})).rejects.toBeInstanceOf(ApiError);expect(fetch).not.toHaveBeenCalled();});
  it('limits student preview assignments and submission evidence',async()=>{setDemo('STUDENT');const rows=await request<{status:string}[]>('/assignments/');expect(rows.every(a=>['PUBLISHED','CLOSED'].includes(a.status))).toBe(true);const run=await request<{results:unknown[]}>('/assignments/a/submissions/b/grading-runs/latest');expect(run.results).toEqual([]);});
  it('polls only active grading states',()=>{expect(activeRun('QUEUED')).toBe(true);expect(activeRun('RUNNING')).toBe(true);for(const s of ['COMPLETED','FAILED','INCOMPLETE','NOT_GRADEABLE','CANCELLED'])expect(activeRun(s)).toBe(false);});
});
