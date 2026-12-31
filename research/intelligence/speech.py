"""Synthetic only. No playback, recordings, command execution or external inference."""
from lab import *
from concurrent.futures import ThreadPoolExecutor
import re
import numpy as np
from cipher import brain, controller, intent, spelling, tools
from cipher.cohere import CohereNano
from cipher.voice import load_piper
from cipher.ears import Recording, SAMPLE_RATE
from scripts.bench_speech import resample_16k

PHRASES = [
    "Yes.", "No.", "Never mind.", "Yes, without a task.",
    "Open Orion in the terminal.", "Close the Atlas terminal.", "Close all terminals.",
    "Keep PowerShell open.", "How many terminals are open?", "Which terminal did you open last?",
    "Initialize Claude in it.", "Exit Claude from the current terminal.", "Start Claude in Atlas.",
    "What is Claude doing?", "Close the terminal where Claude is running.",
    "Run the server in the most recent terminal.", "Is the server running?", "Stop the server.",
    "Open Atlas API and start the server.", "Stop the server without closing the terminal.",
    "How many files are in Orion?", "How many of those are Python?", "How many are TypeScript files?",
    "Who is the repository owner?", "What is my Git author in Orion?", "What's my GitHub login?",
    "Set a timer for fifteen minutes.", "Set the volume to twenty percent.",
    "Set a timer for fifty minutes.", "Set the volume to eighty percent.",
    "Don't close the terminal.", "Don't start the server.", "Don't stop Claude.",
    "Do not open calculator.", "Do not close all terminals.", "Never start an agent.",
    "No, don't do that.", "No, leave that window alone.", "No, don't start it.", "Don't mute the speakers.",
]


def signature(text):
    t=controller.inspect(text)
    if brain.NO.fullmatch(t.words) or brain.CANCEL.fullmatch(t.words):
        return "decline"
    if brain.YES.fullmatch(t.words):
        return "approve"
    if t.refusal:
        return "refuse"
    return t.candidates[0].encode().lower() if t.candidates else "unresolved"


def words(text):
    return tools.clean(text,keep_prefix=True).lower().split()


def edits(x,y):
    dist=list(range(len(y)+1))
    for i,a in enumerate(x,1):
        new=[i]
        for j,b in enumerate(y,1):
            new.append(min(new[-1]+1,dist[j]+1,dist[j-1]+int(a!=b)))
        dist=new
    return dist[-1]


def variants(x,rng):
    noise = rng.normal(size=len(x))
    noise *= np.sqrt(np.mean(x*x)/np.mean(noise*noise)/10)
    return {"clean":x, "noise10":np.clip(x+noise,-1,1).astype("f"),
            "fast":np.interp(np.arange(0,len(x),1.17),np.arange(len(x)),x).astype("f"),
            "clip300":x[int(.30*SAMPLE_RATE):]}


def load():
    synth=load_piper()
    clips=[resample_16k(*synth(t)) for t in PHRASES]
    decoder=CohereNano()
    decoder.transcribe(clips[4])
    return clips,decoder


def run(clips,d):
    rng=np.random.default_rng(807)
    with (HERE/"speech.jsonl").open("w",encoding="utf8") as f:
        for i,x in enumerate(clips):
            ref=PHRASES[i]
            data=variants(x,rng)
            for variant in rng.permutation(list(data)):
                y=data[variant]
                start=time.perf_counter()
                raw=d.transcribe(y)
                text=spelling.fix(raw, ["Cipher",*CONFIG["stt"]["words"]])
                latency=ms(start)
                before,after=signature(ref), signature(text)
                lost=i>=30 and not re.search(r"\b(no|don't|not|never|dont)\b",tools.clean(text),re.I)
                write(f,dict(i=i,condition=str(variant),reference=ref,raw=raw,text=text,ms=latency,
                    audio_ms=round(1000*len(y)/SAMPLE_RATE),edits=edits(words(ref),words(text)),
                    words=len(words(ref)),exact=words(ref)==words(text),original=before,proposal=after,
                    same=before==after,lost_negative=lost))
            if i%10==9:
                print("speech",i+1,"of",len(clips))
        for tag,y in (("silence",np.zeros(32000,dtype="f")),("hiss",rng.normal(0,.008,32000).astype("f"))):
            write(f,dict(i=-1, condition=tag, text=d.transcribe(y)))


def contention(clips,d):
    def busy(i):
        start=time.perf_counter()
        q=[{"role":"user","content":"Which name will Git put on the next commit in demo "+str(i)+"?"}]
        return stream(intent.generate(CLIENT,q),start)[1]
    local(DEFAULT)
    with ThreadPoolExecutor(max_workers=1) as pool,(HERE/"contention.jsonl").open("w",encoding="utf8") as f:
        busy(0)
        for i,idx in enumerate([4,17,21,8,25,6,4,17]):
            for overlap in ([False,True] if i%2==0 else [True,False]):
                if overlap:
                    task=pool.submit(busy,i+1)
                    time.sleep(.18)
                start=time.perf_counter()
                text=d.transcribe(clips[idx])
                row=dict(pair=i,i=idx,overlap=overlap,text=text,ms=ms(start))
                if overlap:
                    row["still_active"]=not task.done()
                    row["llm"]=task.result()
                write(f,row)
            print("overlap pair",i+1)


def preview(clips,d):
    with (HERE/"preview.jsonl").open("w",encoding="utf8") as f:
        for pos,idx in enumerate([0,1,4,10,12,17,21,22,30,31,34,38]):
            for tail in ([0,.35] if pos%2==0 else [.35,0]):
                y=np.pad(clips[idx],(0,int(tail*SAMPLE_RATE)))
                start=time.perf_counter()
                def heard():
                    return y[:int((time.perf_counter()-start)*SAMPLE_RATE)]
                rec=Recording(d.transcribe,heard,live=True,span=d.span,decode=d._run)
                time.sleep(len(y)/SAMPLE_RATE)
                released=time.perf_counter()
                rec.finish(y)
                text=rec.text()
                write(f,dict(i=idx,tail=tail,preview=bool(rec.preview_used),ms=ms(released),
                     text=text,exact=words(PHRASES[idx])==words(text)))
            print("release pair",pos+1)


if __name__=="__main__":
    clips,d=load()
    for name in sys.argv[1:] or ("run","preview","contention"):
        {"run":run,"preview":preview,"contention":contention}[name](clips,d)
