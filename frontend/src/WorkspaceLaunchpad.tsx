import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Code2, Layers3, ScanLine, Sparkles } from 'lucide-react';
import type { Assignment } from './types';
import { useSession } from './ui';

export function WorkspaceLaunchpad({assignments}:{assignments:Assignment[]}) {
  const {user,demo}=useSession();
  const [selected,setSelected]=useState('');
  const assignment=assignments.find(a=>a.id===selected)||assignments.find(a=>a.status==='PUBLISHED')||assignments[0];
  const student=user.role==='STUDENT';
  const links=student ? [
    {path:'solve',icon:Code2,title:'Code workspace',description:'Read the problem and shape your solution.'},
    {path:'rubrics',icon:ScanLine,title:'Understand the rubric',description:'See what your work will be assessed against.'},
    {path:'submissions',icon:Layers3,title:'Your submissions',description:'Revisit attempts and available results.'},
  ] : [
    {path:'submissions',icon:Code2,title:'Review submissions',description:'Inspect source and evaluation evidence.'},
    {path:'rubrics',icon:ScanLine,title:'Assessment criteria',description:'Keep expectations clear and measurable.'},
    {path:'experiments',icon:Layers3,title:'Reliability lab',description:'Explore repeatability and human agreement.'},
  ];
  return <section className="workspace-launchpad" aria-labelledby="launchpad-title">
    <div className="launchpad-intro"><div className="launchpad-orb" aria-hidden="true"><Sparkles size={25}/></div><div><span className="eyebrow">{demo?'EXPLORE THE WORKSPACE':'YOUR NEXT STEP'}</span><h2 id="launchpad-title">{student?'Make room for your next idea.':'A clearer path from code to evidence.'}</h2><p>{student?'Choose a challenge, understand the expectations, and get into flow.':'Move between submissions, criteria, and research in one place.'}</p></div><span className="launchpad-role">{student?'Student workspace':'Staff workspace'}</span></div>
    {assignment ? <><label className="launchpad-select">Working assignment<select value={assignment.id} onChange={e=>setSelected(e.target.value)}>{assignments.map(a=><option key={a.id} value={a.id}>{a.title}</option>)}</select></label><div className="launchpad-actions">{links.map(({path,icon:Icon,title,description},i)=><Link key={path} className="launchpad-action" to={`/assignments/${assignment.id}/${path}`}><span className="launchpad-number">0{i+1}</span><Icon size={22} aria-hidden="true"/><strong>{title}</strong><p>{description}</p><ArrowUpRight className="launchpad-arrow" size={19} aria-hidden="true"/></Link>)}</div></> : <p className="launchpad-empty">Assignment shortcuts will appear here when assignments are available.</p>}
  </section>;
}
