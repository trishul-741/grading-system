export class ApiError extends Error { constructor(public status: number, message: string) { super(message); } }
let accessToken: string | null = null;
let demoRole: import('./types').Role | null = null;
export function setDemo(role: import('./types').Role | null) { demoRole = role; }
let expiryTimer: ReturnType<typeof setTimeout> | undefined;
export function setToken(token: string | null, seconds?: number) { accessToken = token; clearTimeout(expiryTimer); if (token && seconds) expiryTimer = setTimeout(() => { accessToken = null; window.dispatchEvent(new Event('session-expired')); }, seconds * 1000); }
export function errorMessage(detail: unknown): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map((item) => `${(item.loc || []).filter((x: string) => x !== 'body').join(' → ')}: ${item.msg}`).join('; ');
  return 'The request could not be completed.';
}
const base = ((import.meta as unknown as { env: Record<string,string> }).env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');
export async function request<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  if (demoRole) { if (method !== 'GET') throw new ApiError(403, 'Preview is read-only. Sign in to your backend to save changes.'); const { demoRead } = await import('./demo'); return structuredClone(demoRead(path, demoRole)) as T; }
  let response: Response;
  const requestToken = accessToken;
  try { response = await fetch(base + path, { method, signal, headers: { ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store' }); }
  catch (error) { if ((error as Error).name === 'AbortError') throw error; throw new ApiError(0, 'Cannot reach the API. Check that FastAPI is running and the API proxy is configured.'); }
  if (!response.ok) { const data = await response.json().catch(() => ({})); if (response.status === 401 && path !== '/auth/login' && requestToken !== null && requestToken === accessToken) { setToken(null); window.dispatchEvent(new Event('session-expired')); } throw new ApiError(response.status, errorMessage(data.detail) + (response.status === 404 && path.includes('grading-runs') ? ' The grading feature may be disabled or no run exists yet.' : '')); }
  if (response.status === 204) return undefined as T;
  if (response.headers.get('content-type')?.includes('text/html')) return await response.text() as T;
  return response.json();
}
export const assignmentPath = (id: string) => `/assignments/${encodeURIComponent(id)}`;
export const submissionPath = (a: string, s: string) => `${assignmentPath(a)}/submissions/${encodeURIComponent(s)}`;
export const experimentPath = (a: string, e: string) => `${assignmentPath(a)}/experiments/${encodeURIComponent(e)}`;
export const activeRun = (status?: string) => ['QUEUED', 'RUNNING'].includes(status || '');
export const uuidPattern = '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}';
