"""How often do explicit negative examples, margin and agreement prevent bad proposals?"""
from classifiers import *

def study():
    # This is a follow-up exploratory analysis. Hold out the test set from fitting.
    # Only train and out-of-scope dev examples enter the model. Never optimize
    # on a decision threshold measured against test. "Other" may win directly.
    calibration=np.flatnonzero((parts=="dev")&(truth<0))
    encoders={"char":lexical(words[fit])(words)}
    for name in ("mini","qwen"):
        encoders[name]=unit(np.load(CACHE/(name+fingerprint()+".npy")))
    predictions={}
    report={}
    for key,vectors in encoders.items():
        x=unit(vectors)
        train=np.concatenate([fit,calibration])
        k=x @ x[train].T
        labels=np.eye(len(names)+1)[truth[train]]
        scores=k @ np.linalg.solve(k[train]+.25*np.eye(len(train)),labels)
        p=scores.argmax(axis=1)
        predictions[key]=np.where(p==len(names),-1,p)
        # A curve, not a chosen deployment threshold.
        for gap in (.05,.1,.2,.3,.4):
            top=np.sort(scores,axis=1)[:,-2:]
            predictions[f"{key}_{gap}"]=np.where(top[:,1]-top[:,0]>=gap,predictions[key],-1)
    for left,right in [("char","mini"),("mini","qwen")]:
        a,b=predictions[left],predictions[right]
        predictions[left+"+"+right]=np.where(a==b,a,-1)
    for split in ("test","noise"):
        mask=parts==split
        report[split]={k:metrics(v[mask],truth[mask]) for k,v in predictions.items()}
    save("rejection.json",report)
    with (HERE/"reject.jsonl").open("w",encoding="utf8") as f:
        for i in np.flatnonzero(np.isin(parts,["test","noise"])):
            write(f,dict(split=parts[i],text=words[i],expected=ys[i],
                proposals={name:names[p[i]] if p[i]>=0 else "other" for name,p in predictions.items()}))
if __name__=="__main__":
    study()
