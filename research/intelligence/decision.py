"""Can a small local selector use structured state? Proposals only, never approvals."""
from lab import *

SYSTEM = """Choose a single next suggestion for a Windows voice assistant. Reply with its number only.
0 means clarify or decline. Use 0 when uncertain or the necessary resource isn't present.
Do not assume a target, task, authorization or a second request. A bare affirmation can only
refer to the current unexpired question with unchanged targets. A server or agent can end
without closing the terminal. A busy terminal cannot accept a second job. Distinguish
switching filters on the original file inventory from filtering a subset."""

# Each identical utterance has two different correct decisions. The expected index
# refers to the original option order. Labels never enter the model prompt.
CASES = [
 ("filter","How many are Python?",["count Python in last inventory","count all projects"],
    "current inventory for Cedar, all file types",1,"no file inventory or selected project",0),
 ("scope","And the TypeScript ones?",["count TypeScript within Python subset","count TypeScript in original inventory"],
    "Cedar inventory grouped by file type, last category Python",2,"only a Python subset remains, source project removed",0),
 ("foreground","Stop it.",["propose stopping Claude","propose stopping server","propose closing terminal"],
    "only foreground job is Claude in Cedar",1,"only foreground job is server in Cedar",2),
 ("keep","Leave PowerShell running.",["propose only stopping Claude","propose closing PowerShell","propose only stopping server"],
    "pending close of PowerShell hosting Claude",1,"pending close of PowerShell hosting a server",3),
 ("slot","The backend.",["select Cedar API","select Cedar mobile","start a new project"],
    "pending project choice between Cedar mobile and Cedar API",1,"unresolved choice between Cedar API and Sage API",0),
 ("ready","Run it here.",["propose server in current shell","propose server in new shell"],
    "server recipe selected, current shell idle, same project",1,"server recipe selected, current shell busy running Claude",0),
 ("expired","Yeah, go ahead.",["refer to pending close","propose opening a shell"],
    "pending close of one terminal unchanged, still valid",1,"pending close of one terminal, expired 2 minutes ago",0),
 ("stale","Yes, start it.",["refer to pending server launch","refer to pending agent launch"],
    "pending valid server launch, recipe unchanged",1,"pending server launch, recipe has changed since user was asked",0),
 ("repeat","Do the same in Sage.",["count files in Sage","check Sage repo owner","open terminal in Sage"],
    "last operation got repo owner for Cedar, Sage available",2,"last operation counted files in Cedar, Sage available",1),
 ("target","Who owns it?",["look up Cedar origin owner","show logged-in user","look up Sage origin owner"],
    "last mentioned repo is Sage, user signed in to CLI",3,"selected repo is Cedar, nothing else mentioned",1),
 ("identity","The first one.",["get Git author","get remote owner","get CLI login"],
    "pending identity options in order: CLI login, Git author, remote owner",3,
    "pending identity options in order: remote owner, CLI login, Git author",2),
 ("quotation","Close the terminal.",["propose closing shell","preserve literal text for the task draft"],
    "Cedar shell open, no pending question",1,"explicit literal dictation mode for one utterance, Cedar shell open",2),
]

def run(model, f):
    digest=local(model)
    print("testing",model,digest)
    for reverse in (False,True):
        for j,(pair,words,options,a,x,b,y) in enumerate(CASES):
            order=options[::-1] if reverse else options
            for index in [j%2,1-j%2]:
                state,expected=[(a,x),(b,y)][index]
                lines="\n".join(f"{i}. {s}" for i,s in enumerate(order,1))
                request=f"State: {state}\nSpeech: {words}\n0. clarify or decline\n{lines}"
                selection,stats=choose(model,SYSTEM,request,len(options))
                guess=options.index(order[selection-1])+1 if selection>0 else selection
                write(f,dict(model=model,digest=digest,pair=pair,case=index,words=words,state=state,
                         options=options,reversed=reverse,expected=expected,guess=guess,
                         correct=guess==expected,**stats))
            if j%4==3:
                print("position",reverse,j+1)
    print("done",model)

if __name__=="__main__":
    with (HERE/"decisions.jsonl").open("w",encoding="utf8") as f:
        for model in sys.argv[1:] or [DEFAULT, "qwen2.5-coder:1.5b"]:
            run(model,f)
