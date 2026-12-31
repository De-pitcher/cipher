"""No project inventory or user data. Encode authored splits and a spelling stress set."""
from lab import *
from corpus import corpus
import re
import numpy as np

MODELS={"mini":"all-minilm:22m","qwen":"qwen3-embedding:0.6b"}
CACHE=ROOT/".cipher"/"intelligence"
SOUNDS={"claude":"clawed","agent":"asian","terminal":"determine","git":"get","github":"git hub",
        "server":"sever","console":"council","shell":"shelf","python":"pie thin","timer":"time her",
        "powerShell".lower():"power shell","volume":"vol yum","brightness":"bright ness","file":"phial",
        "files":"phials","open":"weapon","stop":"shop","exit":"exist","close":"clothes","login":"log in"}


def noisy(t):
    words=t.lower().split()
    for i,w in enumerate(words):
        if w in SOUNDS:
            words[i]=SOUNDS[w]
            break
    return "um " + " ".join(words) + " please"


def cases():
    rows=corpus()
    return rows+[("noise",y,noisy(t)) for split,y,t in rows if split=="test"]


def fingerprint():
    return hashlib.sha256(json.dumps(cases()).encode()).hexdigest()[:12]


def encode(label):
    model=MODELS[label]
    digest=local(model)
    def batch(samples):
        return np.array(CLIENT.embed(model=model,input=samples,keep_alive="15m",
                        options={"num_thread":2}).embeddings,dtype="f")
    start=time.perf_counter()
    batch(["warm the encoder"])
    warm=ms(start)
    texts=[r[2] for r in cases()]
    times=[]
    vectors=[]
    for i in range(0,len(texts),16):
        start=time.perf_counter()
        vectors.append(batch(texts[i:i+16]))
        times.append(ms(start))
        if i%128==0:
            print(model,i,len(texts),times[-1],flush=True)
    x=np.concatenate(vectors)
    CACHE.mkdir(exist_ok=True,parents=True)
    np.save(CACHE/(label+fingerprint()+".npy"),x)
    n=len(corpus())
    online=[]
    for idx in np.random.default_rng(82).choice(np.arange(170,n),40,replace=False):
        before=time.perf_counter()
        z=batch([texts[idx]])[0]
        elapsed=ms(before)
        cosine=z @ x[idx]/(np.linalg.norm(z)*np.linalg.norm(x[idx]))
        online.append({"index":int(idx),"ms":elapsed,"cosine_vs_batch":round(float(cosine),6)})
    save(label+"_timing.json",dict(model=model,digest=digest,signature=fingerprint(),warm=warm,
                shape=list(x.shape),batches_ms=times,single=online))
    print(label,spread([r["ms"] for r in online]),'initial',warm,flush=True)


if __name__=="__main__":
    for name in sys.argv[1:] or MODELS:
        encode(name)
