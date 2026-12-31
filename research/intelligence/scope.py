"""Read-only shadow of a typed count result. Evaluate on synthetic snapshots only."""
from lab import *
from collections import Counter
from dataclasses import dataclass
import re
from cipher import workspace
from dialogues import replay, FAMILIES

@dataclass(frozen=True)
class Result:
    source: workspace.FileSet
    selected: workspace.FileSet
    subject: str
    topic: str
    available: bool
    pending: bool

# An experimental grammar for one slot, using values from the live result and the
# tool's type map. Unconsumed words block inheritance. No model-generated targets.
LINKS=set("and also what how about the those these ones there of them many are is files file count number just only which please that within from out same for".split())

def inherit(state,text):
    if (state.pending or not state.available or state.topic!="count"
            or state.subject!=state.source.project or state.selected.project!=state.subject):
        return None
    words=re.findall(r"[a-z0-9]+",text.casefold())
    if not words:
        return None
    domain=set(workspace.EXTENSIONS)|set(state.source.counts)
    spans=[]
    for i in range(len(words)):
        for n in (1,2):
            if i+n<=len(words) and (v:=" ".join(words[i:i+n])) in domain:
                spans.append((i,i+n,v))
    if len(spans)!=1:
        return None
    i,j,value=spans[0]
    rest=words[:i]+words[j:]
    if set(rest)-LINKS:
        return None
    # A sibling facet replaces the previous value. A partitive keeps the subset.
    subset=bool(set(rest)&{"those","these","them","within"})
    source=state.selected if subset else state.source
    return source.project,value,source.filter(value).counts.total()


def trials():
    for p,q in FAMILIES[:2]:
        for value in ("Python","TypeScript","txt","JavaScript","Markdown","Rust"):
            # Independent oracle for fixture counts, including legitimate zeroes.
            target={"Python":3,"TypeScript":2,"txt":5}.get(value,0)
            for form in ("How many are {} files?", "And the {} ones?", "Just {}.",
                         "What about {}?", "How many of those are {}?", "Of these how many are {}?",
                         "Could you break out {}?", "Only {} please", "Give me the {} figure"):
                for history in ("all","subset"):
                    scope=history=="subset" and ("of those" in form.lower() or "of these" in form.lower())
                    yield p,q,history,form.format(value),[p,value.casefold(),0 if scope and value!="Python" else target]
            for history in ("missing","pending","different","unavailable","different_topic"):
                yield p,q,history,f"And the {value} ones?",None
            for form in ("Don't count {}", "Why does {} exist?", "Change {} files",
                         "And {} or csv?", "What about {} in another project?", "And {} tomorrow",
                         "Count {} and open the terminal", "Does {} run here?", "Is {} better?",
                         "Do those {} files have tests?", "Delete {} files", "How old are {} files?"):
                yield p,q,"all",form.format(value),None


def run():
    with (HERE/"scope.jsonl").open("w",encoding="utf8") as f:
        for p,q,history,text,want in trials():
            src=workspace.FileSet(p,Counter(py=3,ts=2,txt=5),"fake")
            selected=src.filter("python") if history=="subset" else src
            state=Result(src,selected,q if history=="different" else p,
                         "count" if history not in {"different_topic","missing"} else "unknown",
                         history!="unavailable",history=="pending")
            start=time.perf_counter()
            got=inherit(state,text)
            elapsed=ms(start)
            # Compare the same inputs in Brain for positive continuations. In the
            # block set we measure solely whether the new shadow over-inherits.
            baseline=None
            if want is not None:
                turns=[(f"How many files are in {p}?",[],"","")]
                if history=="subset":
                    turns.append(("How many are Python files?",[],"",""))
                turns.append((text,[],"",""))
                row=list(replay(p,q,0,turns))[-1]
                found=re.search(r"(\w+) has (\d+) (.+?) files?\b",row["answer"])
                baseline=[found[1],found[3].casefold(),int(found[2])] if found else None
            write(f,dict(history=history,words=text,expected=want,subject=p,shadow=got,
                         baseline=baseline,ms=elapsed))

if __name__=="__main__":
    run()
