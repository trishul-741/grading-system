const { chromium } = require('../../frontend/node_modules/@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1, reducedMotion: 'reduce' });
  const captures = [];
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  async function shot(name, note) {
    await page.locator('.loading').waitFor({state:'hidden', timeout:5000}).catch(()=>{});
    await page.evaluate(()=>document.fonts.ready);
    await page.waitForTimeout(1000);
    await page.screenshot({ path: path.join(__dirname, name+'.png'), fullPage: true });
    captures.push({file:name+'.png',note,url:page.url()});
    console.log('Saved '+name+'.png');
  }
  try {
    await page.goto('http://127.0.0.1:5173/');
    await shot('01-login','Application login screen');
    const health=await page.request.get('http://127.0.0.1:5173/api/');
    fs.writeFileSync(path.join(__dirname,'api-health.json'),JSON.stringify({status:health.status(),body:await health.text()},null,2));
    await page.getByRole('button',{name:'Instructor preview'}).click();
    await shot('02-instructor-assignments','Synthetic instructor preview');
    await page.getByRole('link',{name:/Second largest element/}).click();
    const assignmentUrl=page.url();
    await shot('03-assignment-overview','Synthetic assignment preview');
    for(const [label,name] of [['Rubrics','04-rubrics'],['Test cases','05-test-cases'],['Submissions','06-submissions'],['Reference','07-reference-solution'],['Team','08-team'],['Settings','09-settings']]) {
      await page.getByRole('link',{name:label,exact:true}).click();
      await shot(name,'Synthetic instructor preview');
    }
    await page.getByRole('link',{name:'Experiments',exact:true}).click();
    await shot('10-experiments','Synthetic experiment preview');
    await page.getByRole('link',{name:/Rubric consistency study/}).click();
    await shot('11-experiment-overview','Synthetic experiment preview');
    for(const [label,name] of [['Reliability analysis','12-reliability-analysis'],['Human evaluation','13-human-evaluation'],['Adversarial review','14-adversarial-review']]) {
      await page.getByRole('link',{name:label,exact:true}).click();
      await shot(name,'Synthetic data; not empirical research results');
    }
    await page.getByRole('button',{name:'Sign out',exact:true}).click();
    await page.getByRole('button',{name:'Student preview'}).click();
    await shot('15-student-assignments','Synthetic student preview');
    await page.getByRole('link',{name:/Second largest element/}).click();
    await page.getByRole('link',{name:'Code workspace',exact:true}).click();
    await page.locator('.monaco-editor').first().waitFor();
    await shot('16-code-workspace','Synthetic student preview');
    await page.getByRole('link',{name:'My submissions',exact:true}).click();
    await shot('17-student-submissions','Synthetic student preview');
    await page.getByRole('link',{name:'Review',exact:true}).click();
    await shot('18-student-result','Synthetic student result; not a live grading run');
    await page.getByRole('button',{name:'Sign out',exact:true}).click();
    await page.getByRole('button',{name:'Instructor preview'}).click();
    await page.getByRole('link',{name:/Second largest element/}).click();
    await page.getByRole('link',{name:'Submissions',exact:true}).click();
    await page.getByRole('link',{name:'Review',exact:true}).first().click();
    await shot('19-objective-grading','Synthetic objective grading preview');
    await page.getByRole('button',{name:'LLM rubric',exact:true}).click();
    await shot('20-llm-grading','Synthetic LLM response; not live model output');
  } finally {
    fs.writeFileSync(path.join(__dirname,'capture-manifest.json'),JSON.stringify({capturedAt:new Date().toISOString(),captures,browserErrors:errors},null,2));
    fs.writeFileSync(path.join(__dirname,'README.txt'),'Report screenshots captured from the running local GradeLab application.\nAll authenticated screens use the built-in read-only preview with SYNTHETIC SAMPLE DATA. Scores and graphs are not empirical research results.\napi-health.json records the live frontend-to-backend proxy health check; it does not validate database access or grading workers.\n\n'+captures.map(x=>x.file+' - '+x.note).join('\n'));
    await browser.close();
  }
})().catch(e=>{ console.error(e);process.exitCode=1; });
