import { motion } from 'framer-motion';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, ArrowRight, Check, Clock3, Code2, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react';
import { assignmentPath } from './api';
import { Badge, date, Empty, ErrorBox, Loading, Section, useResource, useSession } from './ui';
import type { Assignment, GradingRun, Submission } from './types';

export function useReducedMotion() {
  const read = () => typeof window === 'undefined' || window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset.motion === 'off';
  const [reduced, setReduced] = useState(read);
  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const change = () => setReduced(read());
    const observer = new MutationObserver(change);
    observer.observe(document.documentElement, {attributes:true, attributeFilter:['data-motion']});
    media.addEventListener('change', change);
    change();
    return () => {observer.disconnect(); media.removeEventListener('change', change);};
  }, []);
  return reduced;
}

export function GradingPipeline({ status, kind }: { status: string; kind: 'objective'|'llm' }) {
  const complete = status === 'COMPLETED';
  const running = status === 'RUNNING';
  const queued = status === 'QUEUED';
  const interrupted = !complete && !running && !queued;
  const stages = ['Queued', kind === 'objective' ? 'Code execution' : 'Rubric evaluation', complete ? 'Completed' : interrupted ? status.toLowerCase().replaceAll('_',' ') : 'Result'];
  return <div className="pipeline" aria-label={`Evaluation status: ${status}`}>
    <ol>{stages.map((s,i) => <li key={i} className={(complete || running && i===0 ? 'done ' : '') + ((queued && i===0 || running && i===1) ? 'current ' : '') + (interrupted && i===2 ? 'interrupted' : '')} aria-current={queued&&i===0||running&&i===1||!queued&&!running&&i===2?'step':undefined}><span>{complete || running&&i===0 ? <Check size={16}/> : i===0 ? <Clock3 size={16}/> : i===1 ? <Code2 size={16}/> : <ShieldCheck size={16}/>}</span><strong>{s}</strong></li>)}</ol>
    <p>{interrupted ? 'This attempt has no completed evaluation. Review the status and error details below.' : running ? 'Worker is processing this attempt. Status refreshes every 3 seconds.' : queued ? 'Waiting for an available worker.' : 'Evaluation finished. Review the evidence below.'}</p>
  </div>;
}

export function RubricBreakdown({run}: {run:GradingRun}) {
  return <div className="rubric-breakdown" aria-label="Criterion score breakdown">{run.results.map((r,i) => {
    const max=Number(r.max_marks), score=r.awarded_marks==null?null:Number(r.awarded_marks);
    const valid=score!==null&&Number.isFinite(score)&&Number.isFinite(max)&&max>0&&score>=0&&score<=max;
    return <div key={r.id||i}><div><span>{r.name}</span><strong>{valid?`${score} / ${max}`:'Unavailable'}</strong></div><div className="criterion-track" role={valid?'meter':undefined} aria-label={r.name} aria-valuemin={valid?0:undefined} aria-valuemax={valid?max:undefined} aria-valuenow={valid?score!:undefined}><span style={{width:valid?`${score!/max*100}%`:'0%'}}/></div></div>;
  })}</div>;
}

export function ActivityFeed({assignments}:{assignments:Assignment[]}) {
  const {demo}=useSession();
  const [selected,setSelected]=useState('');
  const id=assignments.some(a=>a.id===selected)?selected:assignments[0]?.id;
  const q=useResource<Submission[]>(`${assignmentPath(id||'')}/submissions/`,!!id,()=>!demo);
  if(!id)return null;
  const entries=[...(q.data||[])].sort((a,b)=>Date.parse(b.submitted_at)-Date.parse(a.submitted_at)).slice(0,5);
  return <Section title="Submission activity" subtitle={demo?'Sample activity · preview data':'Latest submissions for the selected assignment · refreshes every 3 seconds'} action={<button className="icon-button" aria-label="Refresh submission activity" disabled={q.isFetching} onClick={()=>q.refetch()}><RefreshCw size={17} className={q.isFetching?'spin':''}/></button>}>
    <label className="field activity-filter">Assignment<select value={id} onChange={e=>setSelected(e.target.value)}>{assignments.map(a=><option key={a.id} value={a.id}>{a.title}</option>)}</select></label>
    <ErrorBox error={q.error} retry={()=>q.refetch()}/>{q.isPending?<Loading/>:!q.error&&!entries.length?<Empty title="No submission activity">New submissions will appear here after students submit their code.</Empty>:!q.error&&<div className="activity-list">{entries.map(s=><Link key={s.id} className="activity-row" to={`/submission/${id}/${s.id}`}><span className="activity-symbol"><Activity size={18}/></span><div><strong>Submission #{s.submission_number}</strong><small>{date(s.submitted_at)}</small></div><Badge value={s.status}/><ArrowRight size={16}/></Link>)}</div>}
  </Section>;
}

export function CodeIllustration(){const reduced=useReducedMotion();const enter={hidden:{opacity:0,y:14},visible:{opacity:1,y:0}};return <motion.div className="code-studio" aria-hidden="true" initial={reduced?false:'hidden'} animate="visible" transition={{staggerChildren:reduced?0:.12}}><motion.div className="studio-heading" variants={enter} transition={{duration:reduced?0:.4}}><span className="studio-kicker">FROM LOGIC TO LEARNING</span><span className="studio-language">C++</span></motion.div><motion.div className="studio-float" animate={reduced?{y:0,rotate:0}:{y:[0,-16,0],rotate:[-.35,.35,-.35]}} transition={reduced?{duration:0}:{duration:4.8,repeat:Infinity,ease:'easeInOut'}}><motion.div className="studio-editor" variants={enter} transition={{type:'spring',stiffness:150,damping:23,duration:reduced?0:undefined}}><motion.div className="studio-glow" animate={reduced?{opacity:.25}:{opacity:[.15,.7,.15]}} transition={reduced?{duration:0}:{duration:4.8,repeat:Infinity,ease:'easeInOut'}}/><div className="studio-editor-head"><span className="studio-file"><Code2 size={15}/>solution.cpp</span><span className="studio-dots"><i/><i/><i/></span></div><div className="studio-code"><motion.div initial={reduced?false:{opacity:0,x:-7}} animate={{opacity:1,x:0}} transition={{duration:reduced?0:.35,delay:reduced?0:0.68}}><em>01</em><code><span className="syntax-muted">// Start with a clear idea.</span></code></motion.div><motion.div initial={reduced?false:{opacity:0,x:-7}} animate={{opacity:1,x:0}} transition={{duration:reduced?0:.35,delay:reduced?0:0.76}}><em>02</em><code><span className="syntax-purple">int</span>{' solve(vector<int> values) {'}</code></motion.div><motion.div className="studio-line-highlight" initial={reduced?false:{opacity:0,x:-7}} animate={{opacity:1,x:0}} transition={{duration:reduced?0:.35,delay:reduced?0:0.84}}><em>03</em><code>{'  '}<motion.span className="syntax-mint" animate={reduced?{opacity:1}:{opacity:[1,.55,1]}} transition={reduced?{duration:0}:{duration:2,repeat:2,ease:'easeInOut'}}>sort</motion.span>{'(values.begin(),'}</code></motion.div><motion.div initial={reduced?false:{opacity:0,x:-7}} animate={{opacity:1,x:0}} transition={{duration:reduced?0:.35,delay:reduced?0:0.92}}><em>04</em><code>{'       values.end());'}</code></motion.div><motion.div initial={reduced?false:{opacity:0,x:-7}} animate={{opacity:1,x:0}} transition={{duration:reduced?0:.35,delay:reduced?0:1.00}}><em>05</em><code>{'  '}<span className="syntax-purple">return</span>{' values.back();'}</code></motion.div><motion.div initial={reduced?false:{opacity:0,x:-7}} animate={{opacity:1,x:0}} transition={{duration:reduced?0:.35,delay:reduced?0:1.08}}><em>06</em><code>{'}'}</code></motion.div></div><div className="studio-editor-foot"><span><i/>Structured thinking</span><span>Readable by design</span></div></motion.div></motion.div><motion.div className="studio-flow" variants={{hidden:{},visible:{transition:{staggerChildren:reduced?0:.1}}}}>{[{icon:Code2,label:'Code',hint:'Express your idea'},{icon:ShieldCheck,label:'Tests',hint:'Check behavior'},{icon:Sparkles,label:'Feedback',hint:'Understand why'}].map(({icon:Icon,label,hint},i)=><motion.div className="studio-step" key={label} variants={{hidden:enter.hidden,visible:{opacity:1,y:reduced?0:[0,-7,0],transition:{opacity:{duration:reduced?0:.4},y:reduced?{duration:0}:{type:"tween",duration:4.2+i*.4,repeat:Infinity,ease:"easeInOut",delay:i*.35}}}}} whileHover={reduced?undefined:{y:-7,scale:1.025,borderColor:'#b7a4ffaa',boxShadow:'0 12px 24px -10px #0008'}} transition={reduced?{duration:0}:{type:'spring',stiffness:250,damping:20}}><div className="studio-step-top"><span><Icon size={17}/></span><small>0{i+1}</small></div><strong>{label}</strong><p>{hint}</p></motion.div>)}</motion.div><motion.div className="studio-caption" variants={enter} transition={{duration:reduced?0:.4}}>ILLUSTRATIVE WORKFLOW <span>?</span> NOT A LIVE RESULT</motion.div></motion.div>}

export function EvidenceLink({e,onSelect}:{e:Record<string,unknown>;onSelect:(range:[number,number])=>void}) {
  const start=e.line_start??e.start_line, end=e.line_end??e.end_line??start;
  if(typeof start!=='number'||typeof end!=='number'||!Number.isInteger(start)||!Number.isInteger(end)||start<1||end<start)return null;
  return <button className="text-button evidence-link" onClick={()=>onSelect([start,end])}><Code2 size={14}/>View lines {start}–{end} in source <ArrowRight size={14}/></button>;
}
