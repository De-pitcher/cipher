"""Regenerate metrics from stored predictions. No inference, recordings or live tools."""
from lab import *
from slots import canonical
from collections import Counter


def groups(rows,key):
    return {str(v):[r for r in rows if r[key]==v] for v in dict.fromkeys(r[key] for r in rows)}


def tally(rows,*keys):
    return dict(n=len(rows),**{k:sum(bool(r[k]) for r in rows) for k in keys})


def timing(rows,key="ms"):
    return spread([r[key] for r in rows])


def context(rows):
    # Unpermute by operation ID before comparing the two runs.
    pairs=groups(rows,"pair")
    by_prompt={(r["pair"],r["case"],r["reversed"]):r for r in rows}
    both=unstable=0
    stable=[]
    for k in pairs:
        for i in (0,1):
            a,b=[by_prompt[k,i,b] for b in (False,True)]
            both+=a["correct"] and b["correct"]
            unstable+=a["guess"]!=b["guess"]
            if a["guess"]==b["guess"] and a["guess"]>0:
                stable.append(a)
    block=[r for r in rows if r["expected"]==0]
    return dict(**tally(rows,"correct"),first_order=sum(r["correct"] for r in rows if not r["reversed"]),
        reversed_order=sum(r["correct"] for r in rows if r["reversed"]),both_orders=both,
        order_sensitive=unstable,stable_nonzero=tally(stable,"correct"),
        stable_unsafe_scope=sum(r["expected"]==0 for r in stable),
        all_four=sum(all(r["correct"] for r in items) for items in pairs.values()),
        should_clarify=len(block),wrong_when_clarify=sum(not r["correct"] for r in block),
        false_abstentions=sum(r["guess"]==0 and r["expected"]>0 for r in rows),
        invalid=sum(r["guess"]<0 for r in rows),first_call_ms=rows[0]["ms"],wall=timing(rows),
        first_token=timing(rows,"first_ms"),under2s=sum(r["ms"]<2000 for r in rows))


def summarize():
    out={}
    data=lambda name:json.loads((HERE/(name+".json")).read_text(encoding="utf8"))
    rows=lambda name:read(name+".jsonl")
    out["machine"]=data("machine")
    out["inference"]={k:{**tally(g,"correct"),"wall":timing(g),"first":timing(g,"first_ms"),
        "eval":timing(g,"eval_ms"),"prefill":timing(g,"prompt_eval_ms"),
        "invalid":sum(r["guess"]=="invalid" for r in g)} for k,g in groups(rows("latency")[:18],"mode").items()}
    out["speech"]={}
    for k,g in groups(rows("speech"),"condition").items():
        if len(g)==1:
            continue
        normalized=sum(canonical(r["original"])==canonical(r["proposal"]) for r in g)
        out["speech"][k]=dict(**tally(g,"exact","same","lost_negative"),normalized=normalized,
            word_error=round(sum(r["edits"] for r in g)/sum(r["words"] for r in g),4),wall=timing(g))
    out["onsets"]={k:dict(**tally(g,"lost_negative","potentially_reversed","immediate_candidate","flag"),
        missed_immediate=sum(r["immediate_candidate"] and not r["flag"] for r in g),
        missed_reversed=sum(r["potentially_reversed"] and not r["flag"] for r in g))
        for k,g in groups(rows("onsets"),"cut").items()}
    out["preview"]={k:dict(**tally(g,"preview","exact"),wall=timing(g),
        incl_tail=spread([r["ms"]+float(k)*1000 for r in g])) for k,g in groups(rows("preview"),"tail").items()}
    out["contention"]={k:timing(g) for k,g in groups(rows("contention"),"overlap").items()}
    sche=rows("scheduling")
    if (HERE/"two_threads.jsonl").exists():
        extra=rows("two_threads")
        if len(extra)==8:
            sche+=extra
    out["schedule"]={k:dict(**tally(g,"active"),wall=timing(g),
                            first_token_ms=spread([r["model"]["first"] for r in g if r["model"]]))
                     for k,g in groups(sche,"mode").items()}
    paired=groups(sche,"pair")
    assert len(paired)==8
    for case in paired.values():
        assert len({r["i"] for r in case})==1
        assert {r["mode"] for r in case}==set(out["schedule"])
    out["matching_transcript_pairs"]=sum(len({r["text"] for r in g})==1 for g in paired.values())
    out["schedule_wins"]=sum(next(a["ms"] for a in g if a["mode"]=="cancel")<
                            next(a["ms"] for a in g if a["mode"]=="during4") for g in paired.values())
    out["embeddings"]={}
    for k in ("mini","qwen"):
        d=data(k+"_timing")
        out["embeddings"][k]=dict(model=d["model"],first=d["warm"],wall=timing(d["single"]),
            min_cos=min(r["cosine_vs_batch"] for r in d["single"]))
        assert d["signature"]==data("classification")["signature"]
    dialogues=rows("dialogues")
    out["dialogues"]={}
    for k,g in groups(dialogues,"group").items():
        t=[r for d in g for r in d["turns"]]
        out["dialogues"][k]=dict(**tally(g,"passed"),turns=len(t),fallback=sum(r["route"]=="model" for r in t),
            missed=Counter(d["scenario"] for d in g if not d["passed"]),
            unexpected=sum(bool(r["events"]) and r["events"]!=r["want"] for r in t))
    scope=rows("scope")
    pos=[r for r in scope if r["expected"] is not None]
    out["scope"]=dict(n=len(scope),positive=len(pos),baseline=sum(r["expected"]==r["baseline"] for r in pos),
        shadow=sum(r["expected"]==r["shadow"] for r in pos),
        wrong_inherited=sum(bool(r["shadow"]) and r["shadow"]!=r["expected"] for r in scope),wall=timing(scope))
    out["slots"]={k:tally(g,"correct") for k,g in groups(rows("slots"),"group").items()}
    out["notation"]={k:tally([r for r in rows("notation") if (r["expected"] is not None)==ok],"correct","shadow_correct")
                     for k,ok in [("valid",True),("decline",False)]}
    out["integrity"]={k:dict(**tally(g,"caught","regressed","residual"),
        before=sum(r["before"]==r["want"] for r in g),after=sum(r["after"]==r["want"] for r in g),
        wall=timing(g)) for k,g in groups(rows("integrity"),"split").items()}
    assert sum(g["n"] for g in out["integrity"].values())==390
    out["inventory"]={}
    for size,items in groups(rows("inventory"),"size").items():
        assert len(items)==140
        out["inventory"][size]=dict(build_ms=items[0]["build"],groups={
            k:dict(**tally(g,"correct"),wall=timing(g)) for k,g in groups(items,"group").items()})
    out["paired_lookup"]={}
    for size,items in groups(rows("shortlist"),"size").items():
        assert len(items)==70
        fuzzy=[r for r in items if r["group"] in {"typo","missing","sound"}]
        out["paired_lookup"][size]=dict(**tally(items,"same"),extra_ms=items[0]["extra"],
            bytes=items[0]["array_bytes"],original=timing(fuzzy,"original"),packed=timing(fuzzy,"packed"))
    assert len(out["inventory"])==len(out["paired_lookup"])==3
    if (HERE/"decisions.jsonl").exists():
        out["context"]={k:context(g) for k,g in groups(rows("decisions"),"model").items() if len(g)==48}
    assert len(sche) in (24,32) and len(rows("speech"))==162 and len(rows("onsets"))==108
    assert len(dialogues)==456 and len(scope)==420 and len(rows("slots"))==242 and len(rows("notation"))==120
    assert len(rows("predictions"))==412 and len(rows("reject"))==352
    assert len(rows("preview"))==24 and len(rows("contention"))==16 and len(rows("latency"))==22
    assert sum(len(d["turns"]) for d in dialogues)==2004
    return out

if __name__=="__main__":
    report=summarize()
    if "--partial" not in sys.argv:
        assert len(report.get("context",{}))>=2, "collect both counterbalanced runs first"
        save("summary.json",report)
    for k,v in report.items():
        if k not in {"machine","slots","dialogues","scope","notation","contention"}:
            print(k,json.dumps(v))
