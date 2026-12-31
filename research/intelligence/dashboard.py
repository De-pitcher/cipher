"""Write a self-contained report with searchable, inert example text."""
from lab import HERE, json, read

def data():
    from challenge import cases
    from probe_plans import CASES
    get=lambda name: json.loads((HERE/(name+".json")).read_text(encoding="utf8"))
    summary=get("summary")
    samples=[]
    def add(section,item,target,result,passed):
        samples.append([section,item,str(target),str(result),bool(passed)])
    challenge=get("challenge_results")
    failed={r["case"]:r for r in challenge["failures"]}
    rows=list(cases())
    for j, (kind, words, _, expected) in enumerate(rows):
        add("New workspace questions", words, ", ".join(expected) or "Decline",
            failed[j]["got"] if j in failed else "Matched", j not in failed)
    learned=[]
    for path in sorted(HERE.glob("learned_*.json")):
        result=get(path.stem)
        learned.append(result["summary"])
        for r in result["cases"]:
            add("Trained / "+result["summary"]["model"], rows[r["case"]][1], r["want"],
                r["got"], r["want"]==r["got"])
    for path in sorted(HERE.glob("plans_*.jsonl")):
        for r in read(path.name):
            add("Selector / "+r["model"], CASES[r["i"]][1], r["want"], r["got"], r["want"]==r["got"])
    for r in read("decisions.jsonl"):
        choice=lambda k: r["options"][k-1] if k>0 else "Clarify" if k==0 else "Invalid"
        add(r["model"],r["words"]+" / "+r["state"]+" / "+("B" if r["reversed"] else "A"),
            choice(r["expected"]),choice(r["guess"]),r["correct"])
    for r in read("dialogues.jsonl"):
        if r["trial"]==0:
            for turn in r["turns"]:
                add("Dialogue",r["scenario"]+" / "+turn["text"]," ".join(turn["want"]) or turn["match"] or "No change",
                    turn["answer"]+" "+" ".join(turn["events"]),turn["passed"])
    for r in read("speech.jsonl"):
        if r["i"]>=0:
            add("Speech",r["condition"],r["reference"],r["text"],r["exact"])
    for name in ("slots","notation","scope"):
        for r in read(name+".jsonl"):
            want=r["expected"]
            got=r["shadow"] if name=="scope" else r["actual"]
            add(name.capitalize(),r.get("text") or r["history"]+" / "+r["words"],want or "Decline",
                got or "Abstain",want==got)
    for r in read("integrity.jsonl"):
        add("Number guard", r["text"], r["want"] or "Decline",
            r["after"] or "Abstain",r["want"]==r["after"])
    for r in read("reject.jsonl"):
        if r["split"]=="test":
            for key in ["mini","qwen","mini+qwen"]:
                got=r["proposals"][key]
                add("Reject / "+key,r["text"],r["expected"],got,got==r["expected"])
    return dict(samples=samples,summary=summary,runtime=get("runtime"),results=get("classification")["results"],
                reject=get("rejection"),challenge=challenge["scores"],learned=learned,
                workspace=get("workspace_results"))

HTML="""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Cipher • Local evaluation</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6f5ef;color:#152d31;font:16px/1.55 system-ui,sans-serif}
main{max-width:1160px;margin:auto;padding:28px 4vw 60px}h1{font-size:clamp(2rem,5vw,4rem);line-height:1.08;letter-spacing:-.05em;margin:.3em 0}
h2{margin:1.7em 0 .25em;letter-spacing:-.025em}p{max-width:82ch;margin:.4em 0 1em;color:#40565b}
small,b,label{font-weight:650}small{letter-spacing:.13em;color:#116454}
header{border-bottom:1px solid #c0cfca;padding:20px 0}.panel{display:grid;grid-template-columns:repeat(auto-fit,minmax(225px,1fr));gap:12px}
article{background:white;padding:16px 18px;border-radius:10px;border:1px solid #d8dfda}
strong{display:block;font-size:1.65rem;font-variant-numeric:tabular-nums;color:#116454}
.flex{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:14px 0}
select,input,button{font:inherit;border:1px solid #94aaa1;border-radius:6px;padding:7px;background:white;color:inherit;max-width:100%}button{cursor:pointer}
button:disabled{opacity:.45}table{width:100%;border-collapse:collapse;text-align:left;background:white;font-size:.92rem}
th,td{border-bottom:1px solid #dde3df;padding:10px;vertical-align:top;overflow-wrap:anywhere}th{background:#153b40;color:white}
.scroll{overflow:auto;border-radius:8px}#table td{min-width:95px;font-variant-numeric:tabular-nums}
#examples{table-layout:fixed}#examples th:last-child{width:70px}.miss{color:#ac3924}.pass{color:#076d53}
.bar{background:#e0ede8;height:7px;margin:5px 0}.bar i{display:block;background:#16836c;height:100%}
@media(max-width:660px){#examples{table-layout:auto}#examples td{min-width:130px}}
</style>
<main><header><small>CIPHER &nbsp; / &nbsp; LOCAL EXPERIMENTS</small>
<h1>When should Cipher ask?</h1>
<p>Separate what the user said, which operation fits, and whether the target is safe to use. All commands here are inert. Tests used synthetic speech, local models and a simulated desktop.</p></header>
<h2>Workspace investigation experiment</h2>
<p>The fresh test uses 48 new phrasings across six projects with simulated evidence. Half the requests carry a speech warning. Each answer must match the project and the requested facts. The 12 controls test whether the new route declines an unsupported question.</p>
<div class="panel" id="challenge"></div>
<h3>Which operation fits?</h3>
<p>The first study used 36 phrases per model. Warm timings cover selection only. A second study trained two classifiers on 108 examples and scored them on the fresh questions. Classification alone cannot verify a subject or an answer.</p>
<div class="scroll"><table id="planner"><thead><tr><th>Local selector</th><th>Supported matches</th><th>Controls declined</th><th>Median</th><th>95th percentile</th></tr></thead><tbody></tbody></table></div>
<p>Use the case explorer below to read failures. The <a href="INVESTIGATIONS.md">experiment notes</a> explain the test design and limits.</p>
<h2>Earlier regression checks</h2>
<p>The current implementation replayed the original cases. Conversation checks use simulated resources with model fallback disabled. Correct numeric proposals include decisions to ask for confirmation. These repeated fixtures are development checks.</p>
<div class="panel" id="runtime"></div>
<h2>When speech interrupts generation</h2>
<p>Median speech decoding time across eight matched clips per condition. Each competing generation had already emitted a token. The two-thread condition ran separately. No microphone or playback was used.</p>
<div class="panel" id="speed"></div>
<h2>Project lookup at scale</h2>
<p>Each size has 30 paired fuzzy queries. The two indexes return candidates using the same rules. The final column checks all 70 cases at each size, including exact names and missing variants.</p>
<div class="scroll"><table id="lookup"><thead><tr><th>Projects</th><th>Original median</th><th>Prototype median</th><th>Extra build time</th><th>Same results</th></tr></thead><tbody></tbody></table></div>
<h2>Routing trade-offs</h2>
<p>132 supported requests and 44 cases that should be declined or clarified. “Wrong” includes all incorrect selections. Shortlists show whether the target appeared in the first three. A shortlist grants no permission to act.</p>
<div class="flex"><label>Input <select id="split"><option value="test">Held-out text</option><option value="noise">Altered text</option></select></label>
<label>Method <select id="type"><option value="ridge">Ridge classifier</option><option value="nearest">Nearest example</option><option value="centroid">Class centroid</option><option value="ridge_gate">Dev threshold</option><option value="reject">Trained with negatives</option></select></label></div>
<div class="scroll"><table id="table"><thead><tr><th>Input features</th><th>Right / 132</th><th>Top 3 / 132</th><th>Wrong</th><th>Declined / 44 unwanted</th><th>Missed / 132</th></tr></thead><tbody></tbody></table></div>
<h2>When context changes the answer</h2>
<p>Each model saw the same 24 requests twice with reversed answer positions. A pair passes only when the model picked both contextually correct suggestions in both orders.</p>
<div class="panel" id="models"></div>
<h2>Case explorer</h2>
<p>Speech uses normalized word matches. Dialogue shows the first inventory order. Scope shows the read-only prototype. Slots and notation show the original parsing path. Number guard checks the whole utterance. Reject uses the classifier trained with negative examples.</p>
<div class="flex"><select aria-label="Test group" id="group"></select><input type="search" id="q" aria-label="Search cases" placeholder="Search text or result"><label><input id="miss" type="checkbox" checked> Misses only</label></div>
<div class="flex"><button id="back">Previous</button><span id="num" aria-live="polite"></span><button id="next">Next</button></div>
<div class="scroll"><table id="examples"><thead><tr><th>Input or condition</th><th>Expected</th><th>Observed</th><th>Result</th></tr></thead><tbody></tbody></table></div>
<p>All data are included in this file. See README.md for the study design, limitations and rerun instructions.</p></main>
<script>
const d=__DATA__;
const el=s=>document.querySelector(s);
function put(parent,tag,text,cl=''){let e=document.createElement(tag);e.textContent=text;e.className=cl;parent.appendChild(e);return e}
for(const [key,label] of Object.entries({languages:'Language mix',sources:'Source count',activity:'Recent activity',changes:'Git changes',startup:'Launch instructions',readiness:'Startup checks',control:'Unsupported questions'})){
 const row=d.challenge[key],a=put(el('#challenge'),'article',label);
 put(a,'strong',row.passed+' / '+row.total);put(a,'span',key==='control'?'Declined':'Evidence matched')}
function plannerRow(label,ok,skip,times){
 const row=put(el('#planner tbody'),'tr','');
 for(const x of [label,ok,skip,Math.round(times.median)+' ms',Math.round(times.p95)+' ms'])put(row,'td',x)}
for(const [label,t] of Object.entries(d.workspace.selectors)){
 const declined=12-t.false_suggestions;
 plannerRow(label,(t.matched-declined)+' / 24',declined+' / 12',t.ms)}
for(const t of d.learned)plannerRow(t.model+' · trained',t.correct+' / 288',t.rejected+' / 12',t.queries);
const prev=Object.values(d.summary.dialogues).reduce((n,r)=>n+r.passed,0);
for(let [key,label,previous] of [['dialogues','Conversation replays',prev],['filters','File follow-ups',d.runtime.filters.baseline],['numbers','Numeric proposals',d.runtime.numbers.baseline]]){
 const r=d.runtime[key],a=put(el('#runtime'),'article',label),n=r.n??r.runs;
 put(a,'strong',r.passed+' / '+n);put(a,'span','Original '+previous+' / '+n)}
for(let [key,title] of [['idle','Speech alone'],['during4','Generating · 4 threads'],['during2','Generating · 2 threads'],['cancel','After cancellation']]){
 if(!d.summary.schedule[key])continue;
 let a=put(el('#speed'),'article',title),x=d.summary.schedule[key].wall;put(a,'strong',Math.round(x.median)+' ms');
 put(put(a,'div','','bar'),'i','').style.width=100*x.median/d.summary.schedule.during4.wall.median+'%';put(a,'span','Slowest '+Math.round(x.max)+' ms')}
for(let [n,row] of Object.entries(d.summary.paired_lookup)){
 let tr=put(el('#lookup tbody'),'tr','');put(tr,'td',Number(n).toLocaleString('en-US'));
 for(let x of [row.original.median,row.packed.median,row.extra_ms])put(tr,'td',x.toFixed(1)+' ms');
 put(tr,'td',row.same+' / '+row.n)}
for(let [name,m] of Object.entries(d.summary.context)){
 let a=put(el('#models'),'article',name);put(a,'strong',m.all_four+' / 12 pairs');put(a,'div',m.correct+' / 48 decisions correct');
 put(a,'div',m.order_sensitive+' / 24 changed with order');put(a,'div','Median '+Math.round(m.wall.median)+' ms')}
function render(){
 let s=el('#split').value,t=el('#type').value,body=el('#table tbody');body.replaceChildren();
 let entries=t==='reject'?Object.entries(d.reject[s]):['char','mini','qwen','mini_char','qwen_char','stack'].map(k=>[k,d.results[s][k+'_'+t]]);
 for(let [k,r] of entries){let tr=put(body,'tr','');put(tr,'td',k.replaceAll('_',' + '));
 let td=put(tr,'td',r.correct);put(put(td,'div','','bar'),'i','').style.width=r.correct*100/132+'%';
 for(let v of [r.top3??'—',r.wrong,r.rejected_unknown,r.missed]) put(tr,'td',v)}}
for(let g of new Set(d.samples.map(a=>a[0])))put(el('#group'),'option',g);
let page=0;
function show(){
 let q=el('#q').value.toLowerCase(),list=d.samples.filter(a=>a[0]===el('#group').value&&(!el('#miss').checked||!a[4])&&a.join(' ').toLowerCase().includes(q));
 let body=el('#examples tbody');body.replaceChildren();
 for(let a of list.slice(page,page+12)){let tr=put(body,'tr','');for(let v of a.slice(1,4))put(tr,'td',v);put(tr,'td',a[4]?'Pass':'Miss',a[4]?'pass':'miss')}
 el('#num').textContent=list.length?(page+1)+'–'+Math.min(page+12,list.length)+' of '+list.length:'No matching cases';
 el('#back').disabled=page===0;el('#next').disabled=page+12>=list.length}
for(let s of ['#split','#type'])el(s).onchange=render;
for(let s of ['#group','#q','#miss'])el(s).oninput=()=>{page=0;show()};
el('#back').onclick=()=>{page-=12;show()};el('#next').onclick=()=>{page+=12;show()};render();show();
</script></html>"""

if __name__=="__main__":
    payload=json.dumps(data(),ensure_ascii=True,separators=(",",":")).replace("<","\\u003c")
    (HERE/"dashboard.html").write_text(HTML.replace("__DATA__",payload),encoding="utf8")
