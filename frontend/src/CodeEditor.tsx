import Editor, { loader } from '@monaco-editor/react';
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api';
import 'monaco-editor/esm/vs/basic-languages/cpp/cpp.contribution';
import 'monaco-editor/esm/vs/basic-languages/python/python.contribution';
import 'monaco-editor/esm/vs/basic-languages/java/java.contribution';
import 'monaco-editor/esm/vs/basic-languages/javascript/javascript.contribution';
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker';
import type { Language } from './types';
(self as unknown as { MonacoEnvironment: object }).MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });
export default function CodeEditor({ value, onChange, language = 'CPP', readOnly = false }: { value: string; onChange?: (value: string) => void; language?: Language; readOnly?: boolean }) { return <div className="editor-wrap"><Editor height="420px" language={{ CPP: 'cpp', PYTHON: 'python', JAVA: 'java', C: 'c', JAVASCRIPT: 'javascript' }[language]} theme="vs-dark" value={value} onChange={v => onChange?.(v || '')} loading={<div className="loading">Loading editor…</div>} options={{ readOnly, minimap: { enabled: false }, fontSize: 14, lineHeight: 24, padding: { top: 18 }, scrollBeyondLastLine: false, automaticLayout: true, tabSize: 4, wordWrap: 'on', ariaLabel: readOnly ? 'Submitted source code' : 'Solution source code' }}/></div>; }
