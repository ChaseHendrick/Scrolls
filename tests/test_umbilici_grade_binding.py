"""Synthetic version/grade behavior from the actual viewer source; no browser, CT or network."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get('UMBILICI_APP', ROOT / 'spaces/umbilici/app.js'))
NODE = os.environ.get('NODE') or shutil.which('node')
JS = r'''
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const src = fs.readFileSync(process.argv[1], 'utf8'), which = process.argv[2];
function fn(name) { const start=src.indexOf('function '+name+'('); assert(start>=0,name); const end=src.indexOf('\n}',start); return src.slice(start,end+2); }
function expression(pattern) { const m=src.match(pattern); assert(m,pattern);return m[1]; }
const nodes={}; const node=()=>({dataset:{},style:{},innerHTML:'',addEventListener(){}});
const old={source:'finder',kind:'model',file:'old.json',sha256:'old-sha',note:'',grade:'FLAG',ends:{low:{grade:'FLAG'},high:{grade:'PASS'}},superseded_by:'current.json'};
const current={source:'finder-v2',kind:'model',file:'current.json',sha256:'current-sha',note:'Model output; CT ends not checked.',grade:null,ends:{},superseded_by:null,outside:{low:{hidden:0},high:{hidden:0}}};
const s={scroll:'SYNTHETIC',scan:'scan',volume:'vol',voxel_um:9,shape:[10,10,10],levels:1,pyramid:[],lines:[old,current]};
const S={data:{scrolls:[s],sources:{finder:{label:'old',short:'old'},'finder-v2':{label:'current',short:'current'},person:{label:'person',short:'person'}},frame:'synthetic',made:'fixture'}};
const ctx=vm.createContext({s,S,old,current,name:s.scroll,document:{createElement:node},$:id=>nodes[id]??=node(),nodes,
 statsOf:()=>({}),pairsOf:()=>[],mm:(s,x)=>x,RAW:l=>l.file,linePts:()=>[],lic:()=>'',prizeTag:()=>'',select(){},assert});
vm.runInContext(src.slice(src.indexOf('const isFinder ='),src.indexOf('const onPrize =')),ctx);
vm.runInContext(src.slice(src.indexOf('function usable('),src.indexOf('// ---------- statistics')),ctx);
vm.runInContext('assignRoles(S.data)',ctx);
function run(code){return vm.runInContext(code,ctx);}
const cases={
 stale(){ assert.equal(run('gradeOf(s)'), 'UNVERIFIED'); assert.equal(run('lightOf(bestOf(s))'),'caution'); assert.equal(old.grade,'FLAG');assert.equal(current.grade,null); },
 identity(){ const a=run('summaryOf(s)');assert.equal(a.best_file,'current.json');assert.equal(a.best_sha256,'current-sha');assert.equal(a.best,'finder-v2'); },
 states(){ for(const grade of ['PASS','FLAG','VOID']) {current.grade=grade;assert.equal(run('gradeOf(s)'),grade);} current.grade='PASS';current.untested=true;assert.equal(run('lightOf(bestOf(s))'),'caution');current.untested=false;current.ends={low:{recapped:true}};assert.equal(run('lightOf(bestOf(s))'),'caution'); },
 person(){ const person={source:'person',kind:'person',note:'',file:'person.json',sha256:'person-sha',grade:null};s.lines.push(person);run('assignRoles(S.data)');assert.equal(run('summaryOf(s).best_file'),'person.json');assert.equal(run('gradeOf(s)'),'UNVERIFIED'); },
 reorder(){ s.lines.reverse();assert.equal(run('gradeOf(s)'),'UNVERIFIED');current.grade='FLAG';assert.equal(run('gradeOf(s)'),'FLAG');s.lines=[];assert.equal(run('gradeOf(s)'),'UNVERIFIED');assert.equal(run('summaryOf(s).best_file'),null); },
 exports(){ vm.runInContext(fn('scanRows')+'\n'+fn('scanJSON')+'\n'+fn('lineRows'),ctx);for(const a of [run('scanRows()[0]'),run('scanJSON(s)')]){assert.equal(a.grade,'UNVERIFIED');assert.equal(a.best_file,'current.json');assert.equal(a.best_sha256,'current-sha');}const rows=run('lineRows()');assert.equal(rows.find(x=>x.source==='finder').grade,'FLAG');assert.equal(rows.find(x=>x.source==='finder-v2').grade,'UNVERIFIED');assert.equal(run('scanJSON(s).lines.find(l=>l.source==="finder").grade'),'FLAG'); },
 api(){ const arrow=expression(/^  scans: (\(\) => .*),$/m);const a=run('('+arrow+')()')[0];assert.equal(a.grade,'UNVERIFIED');assert.equal(a.best_file,'current.json');assert.equal(a.best_sha256,'current-sha');const best=expression(/^  best: (\(name\) => .*),$/m);assert.equal(run('('+best+')("SYNTHETIC").grade'),'UNVERIFIED'); },
 partial(){ const g=e=>run('gradeFromEnds('+JSON.stringify(e)+')');
  assert.equal(g({low:{grade:'PASS'},high:{grade:'NOT_CHECKED'}}),'PARTIAL');
  assert.equal(g({low:{grade:'PASS'}}),'PARTIAL');
  assert.equal(g({low:{grade:'NOT_CHECKED'},high:{grade:'NOT_CHECKED'}}),'UNCHECKED');
  assert.equal(g({low:{grade:'PASS'},high:{grade:'PASS'}}),'PASS');
  assert.equal(g({low:{grade:'FLAG'},high:{grade:'NOT_CHECKED'}}),'FLAG');
  assert.equal(g({low:{grade:'VOID'},high:{grade:'PASS'}}),'VOID');
  assert.equal(g({}),null);
  current.ends={low:{grade:'PASS',D_mm:1},high:{grade:'NOT_CHECKED'}};current.grade=run('gradeFromEnds(current.ends)');
  assert.equal(run('gradeOf(s)'),'PARTIAL');assert.equal(run('lightOf(bestOf(s))'),'caution');
  assert.equal(run('endText(current,"high")'),'high not checked');assert.equal(run('endText(current,"low")'),'low PASS');
  const h=run('endHTML(current,"high")');assert(h.includes('>not checked<'));assert(h.includes('lt-caution'));assert(!h.includes('>PASS<'));
  assert(run('GRADE_TEXT.PARTIAL').includes('not graded PASS'));
  vm.runInContext('const END_KEYS = '+expression(/^const END_KEYS = (.*);$/m)+';\nconst endOf = '+expression(/^const endOf = (.*);$/m)+';',ctx);
  assert.equal(run('JSON.stringify(endOf({grade:"NOT_CHECKED",why:"x",D_mm:null}))'),'{"grade":"NOT_CHECKED"}');
  assert.equal(run('JSON.stringify(endOf({grade:"PASS",recapped:false,D_mm:1.2,extra:1}))'),'{"grade":"PASS","recapped":false,"D_mm":1.2}');
  current.ends={low:{grade:'PASS'},high:{grade:'PASS'}};current.grade=run('gradeFromEnds(current.ends)');assert.equal(run('lightOf(bestOf(s))'),'good'); },
 onlybest(){ const v1={source:'finder',kind:'model',file:'v1.json',note:'',superseded_by:'p.json'},pol={source:'finder-polished',kind:'model',file:'p.json',note:'',superseded_by:'current.json'};
  const v2old={source:'finder-v2',kind:'model',file:'v2old.json',note:'',superseded_by:'current.json'},person={source:'person',kind:'person',file:'person.json',note:''};
  s.lines=[v1,pol,v2old,current,person];S.data.sources.extra={label:'x',short:'x'};S.data.sources['finder-polished']={label:'p',short:'p'};
  run('onlyBestFinder(S.data);assignRoles(S.data)');
  assert.deepEqual(s.lines.map(l=>l.file).sort(),['current.json','person.json']);
  assert.deepEqual(Object.keys(S.data.sources).sort(),['finder-v2','person']);
  assert.equal(run('bestOf(s)').file,'person.json');assert.equal(current.role,'alternate');
  const t={scroll:'T',lines:[{source:'finder',kind:'model',file:'a',note:'',superseded_by:'b'},{source:'finder-polished',kind:'model',file:'b',note:''}]};S.data.scrolls.push(t);S.data.sources.finder={label:'f',short:'f'};S.data.sources['finder-polished']={label:'p',short:'p'};
  run('onlyBestFinder(S.data)');assert.deepEqual(t.lines.map(l=>l.file),['b']); },
 presentation(){ vm.runInContext(fn('railRow'),ctx);const html=run('railRow(s).innerHTML');assert(html.includes('UNVERIFIED'));assert(html.includes('current.json'));assert(!html.includes('>FLAG<'));const card=expression(/    const grade = (.*);/);ctx.l=current;assert(run(card).includes('END CHECK UNVERIFIED'));ctx.l=old;assert(run(card).includes('END CHECK FLAG'));const hover=expression(/    tip.innerHTML = (.*);/);ctx.g=run('gradeOf(s)');assert(run(hover).includes('UNVERIFIED'));assert(!run(hover).includes('>FLAG<'));const light=expression(/arrayGroup.add\(g\);\n      const lt = (.*);/);assert.equal(run(light),'caution'); }
};
assert(cases[which],which);cases[which]();console.log('PASS '+which);
'''

@unittest.skipUnless(NODE, 'Node.js is required for viewer behavior tests')
class GradeBinding(unittest.TestCase):
    def check_case(self, name):
        result = subprocess.run([NODE, '-e', JS, str(APP), name], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    def test_stale_original_does_not_grade_current(self): self.check_case('stale')
    def test_file_and_sha_identity(self): self.check_case('identity')
    def test_existing_grade_and_caution_states(self): self.check_case('states')
    def test_person_best_has_no_inherited_model_grade(self): self.check_case('person')
    def test_order_and_empty_scan(self): self.check_case('reorder')
    def test_csv_json_exports(self): self.check_case('exports')
    def test_api_summary(self): self.check_case('api')
    def test_rail_card_hover_array(self): self.check_case('presentation')
    def test_unchecked_end_is_partial_never_pass(self): self.check_case('partial')
    def test_only_the_best_center_finder_is_shown(self): self.check_case('onlybest')

if __name__ == '__main__': unittest.main(verbosity=2)


class AppParses(unittest.TestCase):
    """The whole app.js must parse: the binding tests above lift single functions and never load the module."""

    def test_app_js_parses(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        import tempfile
        app = Path(__file__).resolve().parents[1] / "spaces" / "umbilici" / "app.js"
        # checked as .mjs: node 22 can pass a broken .js file outside a "type": "module" package
        with tempfile.TemporaryDirectory() as d:
            mjs = Path(d) / "app.mjs"
            mjs.write_text(app.read_text(encoding="utf-8"), encoding="utf-8")
            r = subprocess.run([node, "--check", str(mjs)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
