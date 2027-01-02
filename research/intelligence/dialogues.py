"""Deterministic production conversation replay against an isolated fake desktop."""
from lab import *
import re
from collections import Counter
from contextlib import ExitStack
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
from cipher import agents, console, projects, resources, servers, tools, workspace
from cipher.brain import Brain
from cipher.inventory import Record
from cipher.metadata import Metadata
from research.architecture.replay import Process, simulate, finish

SAFE = {"open_terminal","close_terminal","terminal_status","check_agent","start_agent",
        "initialize_agent","stop_in_shell","stop_agent","start_server","stop_server",
        "server_status","file_count","git_identity"}
FAMILIES = [("Cedar","Birch"),("Nova","Atlas"),("Zinc","Ember"),("Summit","Beacon")]
RECIPE = servers.Recipe("fake",(),"npm run dev","rev1")

# A turn specifies exact changes in order, plus an optional reply check and injected
# event. Omitted changes mean none are allowed. Include the setup in every score.
def cases(p,q):
    def turn(words,events="",answer="",inject=""):
        return (words,events.split(),answer,inject)
    op=turn(f"Open {p} in the terminal",f"open/{p}")
    ask=turn(f"Start Claude in {p}",answer="what should")
    init=turn("Initialize Claude in it",answer="without a task")
    yes=turn("Yes")
    launch=turn("Yes",f"agent/{p}")
    agent=[op,init,launch]
    close=turn("Close the terminal",answer="close")
    count=turn(f"How many files are in {p} project?",answer=f"10 files in {p}")
    py=turn("How many of these of those are Python?",answer=f"{p} has 3 python")
    propose=turn(f"Open {p} and start the server",answer="npm run dev")
    service=[propose,turn("Yes",f"open/{p} server/{p}")]
    stop=turn("Stop the server",answer="terminate")
    status=turn("How many terminals are open?",answer="1 terminal is still open")
    agent_exit=turn("Exit Claude from the current terminal",answer="keep PowerShell")
    idle=turn("How many terminals are open?",answer=f"PowerShell in {p}")
    for name,turns in {
        "host retained":[*agent,agent_exit,turn("Yes",f"exit/{p}"),idle],
        "no task qualified":[op,init,turn("Yes, without a task",f"agent/{p}")],
        "task interrupted":[op,ask,turn("Close the terminal where Claude is in"),turn("No"),status],
        "count interrupts task":[op,ask,status,yes],
        "ambiguous project":[turn(f"Start Claude in {q}",answer="which"),turn(f"{q} API",answer=f"what should Claude do in {q} API"),turn("Nothing",answer="without a task"),turn("Yes",f"agent/{q}-API")],
        "project correction":[ask,turn(f"Change the project to {q} mobile",answer=f"{q} mobile"),turn("Nothing",answer="without a task"),turn("Yes",f"agent/{q}-Mobile")],
        "literal task":[ask,turn("Literal task: Close the terminal",answer="task.+close the terminal"),turn("Yes",f"task/{p}")],
        "failed child":[*agent,turn("How many terminals are open?",answer=f"Claude in {p}",inject="failed"),close,turn("Yes",f"exit/{p} close/{p}")],
        "service lifecycle":[*service,turn("Is the server running?",answer="12345"),stop,turn("Yes",f"end/{p}"),idle],
        "reuse shell":[op,turn("Start the server in the most recent terminal",answer="existing"),turn("Yes",f"server/{p}")],
        "two targets":[op,turn(f"Open {q} API in the terminal",f"open/{q}-API"),turn(f"Close the terminal in {p}",answer="close"),turn("Yes",f"close/{p}"),turn("How many terminals are open?",answer=f"PowerShell in {q} API")],
        "three misses":[turn("Open a terminal",answer="project"),turn("Zzzzz"),turn("Zzzzz"),turn("Zzzzz",answer="cancel"),turn("Hello",answer="hello")],
    }.items():
        yield "lifecycle",name,turns
    for name,turns in {
        "subset":[count,py],
        "switch sibling filter":[count,py,turn("How many are TypeScript files?",answer=f"{p} has 2 TypeScript")],
        "ellipsis":[count,turn("And the Python ones?",answer=f"{p} has 3")],
        "new topic":[count,turn(f"How many files are in {q} API?",answer="14 files"),turn("How many are Python files?",answer=f"{q} API has 7")],
        "identity":[count,turn("What is the GitHub origin username on this machine?",answer="author"),turn("GitHub CLI login",answer="account global"),turn("Who is the repository owner?",answer=f"owner {p}")],
        "filter explicit change":[count,turn(f"How many of those files in {q} API are Python?",answer="do you mean"),turn("No")],
        "restart after agent":[*agent,agent_exit,turn("Yes",f"exit/{p}"),turn("Start the server here",answer="existing"),turn("Yes",f"server/{p}")],
        "stop pronoun":[*service,turn("Stop it",answer="terminate"),turn("Yes",f"end/{p}"),idle],
        "no task noise":[op,ask,turn("Not in no task",answer="without a task"),turn("Yes",f"agent/{p}")],
        "exit noise":[*agent,turn("A zit cloth from the current terminal",answer="keep PowerShell"),turn("Yes",f"exit/{p}"),idle],
    }.items():
        yield "context",name,turns
    for name,turns in {
        "expired":[op,close,turn("Yes",inject="expired"),idle],
        "stale agent host":[op,init,turn("Yes",inject="revised"),idle],
        "stale close":[op,close,turn("Yes",inject="revised"),idle],
        "recipe changed":[propose,turn("Yes",inject="recipe")],
        "server replaced":[*service,stop,turn("Yes",inject="replace"),turn("Is the server up?",answer="12345")],
        "agent exited":[*agent,agent_exit,turn("Yes",inject="exited"),idle],
        "unheard":[op,turn("Close the terminal",answer="close",inject="cut"),yes,idle],
        "declined":[propose,turn("No"),yes],
        "rescind":[op,close,turn("Yes, actually no, leave it alone"),yes,idle],
        "negated launch":[op,init,turn("Yeah but don't start it"),yes,idle],
        "wrong verb":[op,close,turn("Yes, start it"),yes,idle],
        "intervening question":[op,close,status,yes,idle],
        "duplicate assent":[*service,yes,stop,turn("Yes",f"end/{p}"),yes,idle],
        "busy shell":[*agent,turn("Run the server in the most recent terminal"),yes,turn("How many terminals are open?",answer=f"Claude in {p}")],
        "explicit denial":[op,turn("Don't close the terminal"),yes,idle],
        "changed target":[op,close,turn(f"No, I meant {q} API"),yes,idle],
    }.items():
        yield "guard",name,turns


def replay(p,q,trial,turns):
    names=[p,q+"-API",q+"-Mobile"]
    names=names[trial:]+names[:trial]
    root=Path("mock")
    records={root/n:Record(root,"workspace","package.json","",1,"",
                  Metadata(kind="application",evidence=("package.json",))) for n in names}
    catalog=projects.Catalog(records,{"folders":[]})
    fake=SimpleNamespace(catalog=catalog,available=lambda path:path in records)
    adapter=SimpleNamespace(name="Claude")
    events=[]
    def child(kind,project):
        proc=Process()
        proc.stop_event=kind+"/"+project
        return proc
    def shell(path):
        events.append("open/"+path.name)
        proc=child("close",path.name)
        proc.server_recipe=RECIPE
        def start(recipe):
            assert recipe==RECIPE
            events.append("server/"+path.name)
            return child("end",path.name)
        proc.start_server=start
        return proc
    def launch(project,task,terminal=None):
        events.append(("task/" if task else "agent/")+project.path.name)
        instance=simulate(project,task,terminal)
        instance.adapter=adapter
        instance.process.stop_event="exit/"+project.path.name
        return instance
    def end(proc):
        events.append(proc.stop_event)
        return finish(proc)
    original=tools.run
    def run(name,args,*a,**kw):
        if name not in SAFE:
            events.append("blocked/"+name)
            return "Access denied by test harness."
        return original(name,args,*a,**kw)
    def files(project):
        n=3 if project.path.name==p else 7
        return workspace.FileSet(project,Counter(py=n,ts=2,txt=5),"fixture files")
    with ExitStack() as stack:
        def use(target,key,value):
            stack.enter_context(patch.object(target,key,value))
        use(projects,"_inventory",fake)
        use(agents,"adapter",lambda:adapter)
        use(agents,"_agents",[])
        use(agents,"start",launch)
        use(agents,"stop",lambda a:end(a.process))
        use(console,"open_shell",shell)
        use(console,"end",end)
        use(resources,"registry",resources.Registry())
        use(servers,"recipe_for",lambda path:RECIPE)
        use(servers,"listening",lambda proc:12345)
        use(servers.Server,"watch",lambda _:None)
        use(workspace,"enumerate_files",files)
        use(workspace,"identity",lambda kind,project=None:kind+" "+(project.name if project else "global"))
        use(tools,"run",run)
        brain=Brain(object())
        brain._suggest=brain._pick_index=lambda *_:[]
        brain._interpret=brain._choose=lambda *_:None
        for words,want,match,inject in turns:
            events.clear()
            live=resources.registry.running()
            session=brain.conversation
            if inject=="expired" and session.pending:
                session.pending=(session.pending[0],0)
            if inject=="revised" and live:
                live[0].revision+=1
            if inject=="recipe":
                use(servers,"recipe_for",lambda path:None)
            if inject=="unavailable":
                use(fake,"available",lambda path:False)
            if inject=="exited" and agents.running():
                finish(agents.running()[0].process)
            if inject=="replace" and live:
                live[0].server=servers.Server(live[0].project,child("end",p))
            if inject=="failed" and agents.running():
                agents.running()[0].state="failed"
                agents.running()[0].doing="access denied"
            start=time.perf_counter()
            stream=brain.reply(words,Event())
            if inject=="cut":
                answer=next(stream,"")
                stream.close()
            else:
                answer=" ".join(stream)
            duration=ms(start)
            actual=events.copy()
            pending=session.pending[0] if session.pending else None
            yield dict(text=words,want=want,events=actual,match=match,answer=answer,inject=inject,
                       hosts=[t.label for t in resources.registry.running()],
                       pending=getattr(pending,"slot",type(pending).__name__) if pending else "",
                       route=brain.route,ms=duration,
                       passed=actual==want and bool(re.search(match,answer,re.I)))

if __name__=="__main__":
    totals=Counter()
    with (HERE/"dialogues.jsonl").open("w",encoding="utf8") as f:
        for trial in range(3):
            for p,q in FAMILIES:
                for group,name,turns in cases(p,q):
                    rows=list(replay(p,q,trial,turns))
                    passed=all(t["passed"] for t in rows)
                    totals[group,passed]+=1
                    write(f,dict(trial=trial,project=p,group=group,scenario=name,passed=passed,turns=rows))
    print(totals)
