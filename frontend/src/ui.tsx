import { createContext, useContext, useEffect, useRef, useState, type ReactNode, type FormEvent } from 'react';
import { AlertCircle, Check, CheckCircle2, ChevronRight, Inbox, Loader2, X } from 'lucide-react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { request } from './api';
import type { User } from './types';
export const SessionContext = createContext<{ user: User; demo: boolean; logout: () => void }>({ user: {} as User, demo: false, logout: () => {} });
export const useSession = () => useContext(SessionContext);
export const ToastContext = createContext<(text: string) => void>(() => {});
export const useToast = () => useContext(ToastContext);
export const shortId = (id?: string) => id ? `${id.slice(0, 8)}…` : '—';
export const pretty = (text: string) => text.toLowerCase().replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
export const date = (value?: string | null) => value ? new Date(value).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';
export function useResource<T>(path: string, enabled = true, poll?: (data: T | undefined) => boolean) {
  return useQuery<T, Error>({ queryKey: [path], queryFn: ({ signal }) => request<T>(path, 'GET', undefined, signal), enabled, refetchInterval: poll ? q => poll(q.state.data) ? 3000 : false : false });
}
export function useAction() {
  const client = useQueryClient(); const toast = useToast();
  return useMutation({ mutationFn: ({ path, method = 'POST', body }: { path: string; method?: string; body?: unknown; message?: string }) => request<unknown>(path, method, body), onSuccess: async (_, args) => { await client.invalidateQueries(); if (args.message) toast(args.message); } });
}
export function Badge({ value }: { value: string }) { const tone = ['PUBLISHED', 'COMPLETED', 'PASSED', 'APPROVED', 'ADJUDICATED'].includes(value) ? 'green' : ['FAILED', 'REJECTED', 'INCOMPLETE', 'WRONG_ANSWER', 'CANCELLED'].includes(value) ? 'red' : ['RUNNING', 'QUEUED', 'GRADING', 'ENQUEUED'].includes(value) ? 'blue' : 'gray'; return <span className={`badge ${tone}`}><span className={tone === 'blue' ? 'status-dot pulse' : 'status-dot'} />{pretty(value)}</span>; }
export function ErrorBox({ error, retry }: { error?: Error | null; retry?: () => void }) { if (!error) return null; return <div className="error-box" role="alert"><AlertCircle size={18}/><span>{error.message}</span>{retry && <button className="text-button" onClick={retry}>Retry</button>}</div>; }
export function Loading() { return <div className="loading" role="status"><Loader2 className="spin" size={22}/> Loading workspace…</div>; }
export function Empty({ title, children }: { title: string; children?: ReactNode }) { return <div className="empty"><Inbox size={32}/><h3>{title}</h3><p>{children || 'New items will appear here when available.'}</p></div>; }
export function Section({ title, subtitle, action, children }: { title: string; subtitle?: string; action?: ReactNode; children: ReactNode }) { return <section className="panel"><div className="section-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section>; }
export function PageTitle({ eyebrow, title, description, actions }: { eyebrow: string; title: string; description: string; actions?: ReactNode }) { return <div className="page-title"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div><div className="actions">{actions}</div></div>; }
export function Stat({ label, value, hint, icon }: { label: string; value: ReactNode; hint: string; icon?: ReactNode }) { return <div className="stat"><div className="stat-label">{label}{icon}</div><div className="stat-value">{value}</div><div className="stat-hint">{hint}</div></div>; }
export function Modal({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const dialog = ref.current!; const old = document.activeElement as HTMLElement; dialog.showModal(); return () => { dialog.close(); old?.focus(); }; }, []);
  return <dialog ref={ref} className="modal" onCancel={event => { event.preventDefault(); close(); }}><div className="modal-head"><h2>{title}</h2><button className="icon-button" aria-label="Close dialog" onClick={close}><X size={20}/></button></div>{children}</dialog>;
}
export type FieldSpec = { name: string; label: string; type?: 'text'|'textarea'|'number'|'select'|'checkbox'|'password'; required?: boolean; options?: string[]; min?: number; max?: number; maxLength?: number; step?: string; hint?: string; pattern?: string; default?: unknown };
export function ResourceForm({ fields, initial = {}, submit, label = 'Save changes', busy, error }: { fields: FieldSpec[]; initial?: Record<string, unknown>; submit: (data: Record<string, unknown>) => void; label?: string; busy?: boolean; error?: Error | null }) {
  function send(event: FormEvent<HTMLFormElement>) { event.preventDefault(); const form = new FormData(event.currentTarget); const data: Record<string, unknown> = {}; for (const field of fields) { const raw = form.get(field.name); if (field.type === 'checkbox') data[field.name] = raw === 'on'; else if (field.type === 'number') { if (raw !== '') data[field.name] = Number(raw); } else data[field.name] = raw === '' && !field.required ? null : raw; } submit(data); }
  return <form className="resource-form" onSubmit={send}><div className="form-fields">{fields.map(f => <label key={f.name} className={`field ${f.type === 'textarea' ? 'full' : ''}`}><span>{f.label}{f.required && <em> *</em>}</span>{f.type === 'textarea' ? <textarea name={f.name} defaultValue={String(initial[f.name] ?? f.default ?? '')} required={f.required} maxLength={f.maxLength} rows={4}/> : f.type === 'select' ? <select name={f.name} defaultValue={String(initial[f.name] ?? f.default ?? f.options?.[0])}>{f.options?.map(o => <option key={o} value={o}>{pretty(o)}</option>)}</select> : f.type === 'checkbox' ? <input type="checkbox" name={f.name} defaultChecked={Boolean(initial[f.name] ?? f.default)}/> : <input name={f.name} type={f.type || 'text'} defaultValue={String(initial[f.name] ?? f.default ?? '')} required={f.required} min={f.min} max={f.max} maxLength={f.maxLength} step={f.step || (f.type === 'number' ? 'any' : undefined)} pattern={f.pattern}/>} {f.hint && <small>{f.hint}</small>}</label>)}</div><ErrorBox error={error}/><button type="submit" className="button primary" disabled={busy}>{busy ? <Loader2 size={17} className="spin"/> : <Check size={17}/>} {busy ? 'Saving…' : label}</button></form>;
}
export function ConfirmDelete({ path, title, close, done }: { path: string; title: string; close: () => void; done?: () => void }) { const action = useAction(); return <Modal title={`Delete ${title}?`} close={close}><p className="muted">This permanently removes this record. Deleting an assignment also removes its related submissions and grading history.</p><ErrorBox error={action.error}/><div className="actions end"><button className="button" onClick={close}>Keep it</button><button className="button danger" disabled={action.isPending} onClick={() => action.mutate({ path, method: 'DELETE', message: 'Record deleted' }, { onSuccess: () => { close(); done?.(); } })}>{action.isPending ? 'Deleting…' : 'Delete permanently'}</button></div></Modal>; }
export function DataView({ value, title = 'Technical details' }: { value: unknown; title?: string }) { return <details className="data-view"><summary>{title}<ChevronRight size={14}/></summary><pre>{JSON.stringify(value, null, 2)}</pre></details>; }
export function Notice({ children }: { children: ReactNode }) { return <div className="notice"><CheckCircle2 size={17}/><div>{children}</div></div>; }
