"""Fit tiny classifiers, calibrate abstention on dev only and score unseen paraphrases."""
from lab import *
from vectors import cases, fingerprint, CACHE
from cipher import controller
from collections import Counter
import re
import numpy as np

ROUTES={"open_terminal":"open","close_terminal":"close","terminal_status":"terminals",
        "initialize_agent":"interactive","start_agent":"assign","stop_in_shell":"exit",
        "check_agent":"progress","start_server":"start","stop_server":"stop","server_status":"status",
        "file_count":"count","find_projects":"find","project_facts":"facts","describe_project":"facts",
        "set_timer":"timer","cancel_timer":"cancel_timer","set_volume":"volume","set_brightness":"brightness",
        "get_system_info":"system","open_app":"app"}
WRITE={"app","exit","open","close","interactive","assign","start","stop","timer","cancel_timer","volume","brightness"}
rows=cases()
names=sorted({y for s,y,t in rows if s=="fit"})
fit=np.array([i for i,(s,*_) in enumerate(rows) if s=="fit"])
parts,ys,words=map(np.array,zip(*rows))
truth=np.array([names.index(y) if y in names else -1 for y in ys])
target=np.eye(len(names))[truth[fit]]


def direct(text):
    turn=controller.inspect(text)
    if turn.refusal or not turn.candidates:
        return ""
    p=turn.candidates[0]
    if p.name=="git_identity":
        k=p.args["kind"].lower()
        return "owner" if re.search("owner|origin",k) else "author" if k.startswith("git ") else "account"
    return ROUTES.get(p.name,"")


def grams(text):
    t=" "+" ".join(re.findall("[a-z0-9]+",str(text).casefold()))+" "
    tokens=t.split()
    return Counter(["w="+w for w in tokens]+["p="+a+" "+b for a,b in zip(tokens,tokens[1:])]
                   +[t[i:i+n] for n in (3,4,5) for i in range(len(t)-n+1)])


def lexical(train):
    df=Counter()
    for t in train:
        df.update(grams(t).keys())
    vocab={t:(i,math.log((len(train)+1)/(n+1))+1) for i,(t,n) in enumerate(df.items())}
    def convert(batch):
        matrix=np.zeros((len(batch),len(vocab)),dtype=np.float32)
        for j,text in enumerate(batch):
            for t,n in grams(text).items():
                if t in vocab:
                    k,w=vocab[t]
                    matrix[j,k]=(1+math.log(n))*w
        return unit(matrix)
    return convert


def unit(x):
    return x/np.maximum(1e-9,np.linalg.norm(x,axis=1,keepdims=True))


def learners(x):
    x=unit(x)
    z=x[fit]
    kernel=x @ z.T
    by_class=np.array([kernel[:,truth[fit]==i].max(axis=1) for i in range(len(names))]).T
    centroid=x @ unit(target.T @ z).T
    weights=np.linalg.solve(kernel[fit]+.25*np.eye(len(fit)),target)
    return dict(nearest=by_class,centroid=centroid,ridge=kernel @ weights)


def metrics(pred,gold):
    accepted=pred>=0
    good=(gold==pred)&accepted
    known=gold>=0
    wrong=accepted & (gold!=pred)
    return dict(n=len(pred), known=int(sum(known)),correct=int(sum(good)),
                accepted=int(sum(accepted)),wrong=int(sum(wrong)),
                rejected_unknown=int(sum(~known & ~accepted)),unknown_routed=int(sum(~known & accepted)),
                exact_or_abstain=int(sum(gold==pred)),missed=int(sum(known&~accepted)),
                wrong_write_labels=sum(1 for p in pred[wrong] if names[p] in WRITE))


def gate(scores):
    dev=parts=="dev"
    p=scores.argmax(axis=1)
    first=np.sort(scores,axis=1)[:,-1]
    gap=first-np.sort(scores,axis=1)[:,-2]
    # Prefer coverage subject to no accepted mistakes on calibration; retain a reject-all option.
    candidates=[(0,0,float(10),float(10))]
    for base in np.quantile(first[dev],np.arange(0,1,.05)):
        for margin in np.quantile(gap[dev],np.arange(0,1,.05)):
            use=dev & (first>=base) & (gap>=margin)
            if sum(use)>0 and np.all(p[use]==truth[use]):
                candidates.append((int(sum(use)),-float(margin+base),float(base),float(margin)))
    count,_,base,margin=max(candidates)
    return np.where((first>=base)&(gap>=margin),p,-1),dict(floor=base,margin=margin,n_dev=count)


def evaluate():
    d=[direct(t) for t in words]
    direct_pred=np.array([names.index(y) if y else -1 for y in d])
    lex=lexical(words[fit])
    x={"char":lex(words)}
    for model in ("mini","qwen"):
        x[model]=unit(np.load(CACHE/(model+fingerprint()+".npy")))
    x["mini_char"]=np.column_stack([x["mini"], x["char"]])
    x["qwen_char"]=np.column_stack([x["qwen"], x["char"]])
    x["stack"]=np.column_stack([x["mini"],x["qwen"],x["char"]])
    preds={"direct":direct_pred}
    thresholds={}
    results={}
    train_cost={}
    ranks={}
    for representation,matrix in x.items():
        start=time.perf_counter()
        models=learners(matrix)
        train_cost[representation]=ms(start)
        for head,s in models.items():
            key=representation+"_"+head
            preds[key]=s.argmax(axis=1)
            ranks[key]=np.argsort(-s,axis=1)[:,:3]
            gated,thresholds[key]=gate(s)
            preds[key+"_gate"]=gated
            preds[key+"_direct_first"]=np.where(direct_pred!=-1,direct_pred,gated)
    # Single request timings for the lexical path including featurization.
    z=x["char"][fit]
    w=np.linalg.solve(z@z.T+.25*np.eye(len(fit)),target)
    times=[]
    for text in words[parts=="test"]:
        start=time.perf_counter()
        (lex([text])@z.T@w).argmax()
        times.append(ms(start))
    for split in ("dev","test","noise"):
        on=parts==split
        results[split]={}
        for name,all_pred in preds.items():
            entry=metrics(all_pred[on],truth[on])
            if name in ranks:
                entry["top3"]=int(sum(np.any(ranks[name][on]==truth[on,None],axis=1)))
            results[split][name]=entry
    save("classification.json",dict(signature=fingerprint(),lexical_ms=spread(times),train_ms=train_cost,
            gates=thresholds,results=results))
    with (HERE/"predictions.jsonl").open("w",encoding="utf8") as f:
        for i in np.where(parts!="fit")[0]:
            write(f,dict(i=int(i),split=parts[i],expected=ys[i],text=words[i],direct=d[i],
                ranks={k:[names[p] for p in v[i]] for k,v in ranks.items()},
                approved_by_threshold=[k for k in thresholds if preds[k+"_gate"][i]>=0]))
    for label in ("direct","char_ridge","mini_ridge","qwen_ridge","mini_char_ridge","qwen_char_ridge","stack_ridge"):
        r=results["test"][label]
        print(label,r["correct"],r.get("top3"),r.get("unknown_routed"),results["test"].get(label+"_gate",{}).get("accepted"))
    print("lex",spread(times))


if __name__=="__main__":
    evaluate()
