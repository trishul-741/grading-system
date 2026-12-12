import Editor, { loader } from '@monaco-editor/react';
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api';
import 'monaco-editor/esm/vs/basic-languages/cpp/cpp.contribution';
import 'monaco-editor/esm/vs/basic-languages/python/python.contribution';
import 'monaco-editor/esm/vs/basic-languages/java/java.contribution';
import 'monaco-editor/esm/vs/basic-languages/javascript/javascript.contribution';
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker';
import type { Language } from './types';
import { useEffect, useRef } from 'react';
(self as unknown as { MonacoEnvironment: object }).MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });
export default function CodeEditor({ value, onChange, language = 'CPP', readOnly = false, highlight, fontSize = 14, wordWrap = true, height = '420px' }: { value: string; onChange?: (value: string) => void; language?: Language; readOnly?: boolean; highlight?: [number,number] | null; fontSize?: number; wordWrap?: boolean; height?: string }) {
  const editor=useRef<monaco.editor.IStandaloneCodeEditor|null>(null);
  const decorations=useRef<monaco.editor.IEditorDecorationsCollection|null>(null);
  function reveal(){const ed=editor.current;if(!ed)return;decorations.current?.clear();const count=ed.getModel()?.getLineCount()||0;if(!highlight||highlight[1]>count)return;const [start,end]=highlight;decorations.current=ed.createDecorationsCollection([{range:new monaco.Range(start,1,end,1),options:{isWholeLine:true,className:'source-evidence-highlight',linesDecorationsClassName:'source-evidence-gutter'}}]);ed.revealLinesInCenter(start,end);ed.focus();}
  useEffect(()=>{reveal();},[highlight,value]);
  return <div className="editor-wrap"><Editor height={height} language={{ CPP: 'cpp', PYTHON: 'python', JAVA: 'java', C: 'c', JAVASCRIPT: 'javascript' }[language]} theme="vs-dark" value={value} onMount={ed=>{editor.current=ed;reveal();}} onChange={v=>onChange?.(v||'')} loading={<div className="loading">Loading editor…</div>} options={{readOnly,minimap:{enabled:false},fontSize,lineHeight:Math.round(fontSize*1.7),padding:{top:18},scrollBeyondLastLine:false,automaticLayout:true,tabSize:4,wordWrap:wordWrap?'on':'off',ariaLabel:readOnly?'Submitted source code':'Solution source code'}}/></div>;
}
