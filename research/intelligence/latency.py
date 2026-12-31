"""Isolate prompt, history and output costs. Invoke only inference, never a handler."""
from lab import *
from cipher import intent

CASES = [
    ("How many of these of those are Python?", "file_count", "Python", 1),
    ("How many are Python files?", "file_count", "Python", 1),
    ("Who is the repository owner?", "git_identity", "owner", 2),
    ("Which name will Git use on my next commit?", "git_identity", "author", 3),
    ("Is my development site actually accepting connections?", "server_status", "", 4),
    ("How many of those files in server projects are Python?", "clarify", "", 0),
]
GUIDE = ("Pick an operation for this speech. 0 if uncertain, unrelated or scope changed. "
         "1 filter the previous file set for Python. 2 repository origin owner. "
         "3 Git commit author. 4 development server status.")
STATE = "Selected Orion. Previous result: file count in Orion. One development server. "
HISTORY = [
    {"role":"user","content":"Count files in Orion"},
    {"role":"assistant","content":'{"intent":"file_count","project":"Orion"}'},
    {"role":"tool","content":"Answered from indexed project evidence."},
    {"role":"user","content":"Which terminals are open?"},
    {"role":"assistant","content":'{"intent":"terminal_status"}'},
    {"role":"tool","content":"1 terminal is still open. server in Orion."},
]


def one(mode, i):
    phrase, name, arg, target = CASES[i]
    if mode == "bound":
        index, row = choose(DEFAULT, GUIDE, STATE + phrase, 4)
        return dict(row, correct=index==target, guess=str(index))
    start = time.perf_counter()
    history = (HISTORY if mode == "history" else []) + [dict(role="user",content=phrase)]
    raw, row = stream(intent.generate(CLIENT, history), start)
    plan = intent.decode(raw) if row["finish"] != "length" else None
    # Avoid an unearned hit on the right operation with the wrong argument.
    correct = bool(plan and plan.name==name and
                   (not arg or plan.args.get("extension" if name=="file_count" else "kind","").lower()==arg.lower())
                   and plan.args.get("project","").lower() in {"", "orion", "it", "current"})
    return dict(row, guess=plan.name if plan else "invalid", correct=correct,
                output=raw[:260])


def run():
    print(DEFAULT, local(DEFAULT), source(), flush=True)
    system = intent.system_prompt()
    print(len(system),"system prompt characters")
    save("machine.json",dict(source(),model=DEFAULT,digest=local(DEFAULT),system_chars=len(system),
                             tools=len(intent._available()),ollama_threads=CONFIG["llm"]["threads"]))
    with (HERE/"latency.jsonl").open("w",encoding="utf8") as f:
        for mode, indices in (("history",range(6)), ("bare",reversed(range(6))), ("bound",range(6)),
                              ("history",[1,0]),("bound",[0,1])):
            for i in indices:
                row=one(mode,i)
                write(f,dict(mode=mode,case=i,**row))
                print(mode, i, row["ms"],row["in_tokens"],row["out_tokens"],row["guess"],flush=True)


if __name__=="__main__":
    run()
