"""Plot recorded test outcomes; does not rerun tests or invent grading metrics."""
from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

out = Path(__file__).resolve().parent
data = {
    'source': 'Previously recorded test execution in this project session; not a fresh test run.',
    'backend': {'passed': 630, 'failed': 3, 'setup_errors': 23, 'skipped': 4},
    'frontend_unit': {'passed': 11},
    'browser': {'passed': 5},
    'limitations': 'Browser checks include synthetic preview data and mocked API interactions. These are software validation results, not LLM grading accuracy or human agreement measurements.'
}
(out / 'result-graph-data.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11, 'axes.spines.top': False, 'axes.spines.right': False})
fig, (ax, bx) = plt.subplots(1, 2, figsize=(13, 7.3), gridspec_kw={'width_ratios': [1.25, 1]})
fig.patch.set_facecolor('white')
fig.suptitle('GradeLab — Software Validation Results', fontsize=21, fontweight='bold', y=.96)
fig.text(.5, .895, 'Recorded test outcomes • 660 backend cases • 11 frontend unit tests • 5 browser tests', ha='center', color='#475569', fontsize=11)
colors = ['#16806a', '#cf4446', '#d79720', '#8290a5']
vals = [630, 3, 23, 4]
labels = ['Passed', 'Failed', 'Setup errors', 'Skipped']
ax.pie(vals, colors=colors, startangle=90, counterclock=False, wedgeprops={'width': .24, 'edgecolor':'white'})
ax.text(0, .09, '630 / 660', ha='center', fontsize=24, fontweight='bold', color='#16324a')
ax.text(0, -.16, 'backend cases passed', ha='center', fontsize=12, color='#475569')
ax.set_title('Backend test outcomes', fontsize=14, pad=15)
ax.legend([f'{label}: {v} ({v/sum(vals):.1%})' for label,v in zip(labels,vals)], loc='lower center', bbox_to_anchor=(.5,-.25), frameon=False, ncol=2, fontsize=10)
bars=bx.barh(['Frontend unit tests','Browser tests'],[11,5],color=['#6654d9','#3d83bc'],height=.4)
bx.invert_yaxis()
bx.set_xlim(0,13)
bx.set_xticks([0,2,4,6,8,10,12])
bx.set_xlabel('Number of passing tests')
bx.set_title('Frontend and browser checks', fontsize=14, pad=15)
bx.xaxis.grid(True,alpha=.17)
bx.set_axisbelow(True)
for b,n in zip(bars,[11,5]):
    bx.text(n+.2,b.get_y()+b.get_height()/2,f'{n} / {n} passed',va='center',fontsize=11,fontweight='bold')
fig.text(.06,.13,'Backend limitation: Docker/cgroup incompatibility caused 3 failures and 23 setup errors; 4 tests were skipped.',fontsize=10,color='#475569')
fig.text(.06,.09,'Browser checks include synthetic previews and mocked API interactions. No live LLM accuracy or human-agreement result is shown.',fontsize=9.5,color='#475569')
fig.text(.06,.045,'Source: previously recorded project test runs; this figure does not represent a fresh test execution.',fontsize=9,color='#64748b')
fig.subplots_adjust(left=.06,right=.94,top=.81,bottom=.29,wspace=.48)
fig.savefig(out/'21-validation-results-graph.png',dpi=240,facecolor='white')
fig.savefig(out/'21-validation-results-graph.svg',facecolor='white')
plt.close(fig)
print('Saved PNG and SVG result graphs.')
