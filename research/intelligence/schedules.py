"""Measure interference, cancellation and clipped speech with local synthetic assets."""
from lab import *
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import re
import numpy as np
import speech
from cipher import intent, controller, tools, spelling

# First token is the synchronization point, so cold prefill cannot contaminate
# this particular scheduling comparison. Requests are never dispatched.
def schedules(clips,d,threads=4):
    local(DEFAULT)
    modes=["idle","during4","cancel"]
    # Rotate three conditions in the main block. Two threads run separately.
    output="scheduling.jsonl" if threads==4 else "two_threads.jsonl"
    with ThreadPoolExecutor(max_workers=1) as pool,(HERE/output).open("w",encoding="utf8") as f:
        ids=[4,17,21,8,16,30,11,26]
        # Keep the optional two-thread probe isolated. Switching the already
        # resident runner timed out while collecting this study.
        for j,idx in enumerate(ids):
            for mode in (modes[j%3:]+modes[:j%3] if threads==4 else ["during2"]):
                first=Event()
                cancel=Event()
                def generate():
                    start=time.perf_counter()
                    stream=CLIENT.chat(model=DEFAULT,stream=True,think=False,keep_alive="15m",
                        options={"num_ctx":4096,"num_thread":2 if mode=="during2" else 4,
                                 "temperature":0,"num_predict":24},
                        format=intent.schema(),
                        messages=[dict(role="system",content=intent.system_prompt()),
                                  dict(role="user",content="What can I learn about the history of language number "+str(j)+"?")])
                    first_ms=None
                    pieces=0
                    try:
                        for chunk in stream:
                            if chunk.message.content:
                                if not first.is_set():
                                    first_ms=ms(start)
                                    first.set()
                                pieces+=1
                            if cancel.is_set():
                                break
                    finally:
                        stream.close()
                    return dict(first=first_ms,wall=ms(start),pieces=pieces)
                if mode!="idle":
                    fut=pool.submit(generate)
                    if not first.wait(245 if threads==2 else 105):
                        raise RuntimeError(fut.result())
                key=time.perf_counter()
                if mode=="cancel":
                    cancel.set()
                time.sleep(.40) # user holds the key before decoding
                active=mode!="idle" and not fut.done()
                decoding=time.perf_counter()
                heard=d.transcribe(clips[idx])
                elapsed=ms(decoding)
                info=fut.result() if mode!="idle" else {}
                write(f,dict(pair=j,i=idx,mode=mode,active=active,ms=elapsed,text=heard,
                              after_key_ms=ms(key),model=info))
                time.sleep(.2)
            print("scheduling",threads,j+1)


def edge(clips,d):
    # Match both negative requests and legitimate positives at onset. Probe
    # signal already present as recording starts. Retain scalar diagnostics only.
    idxs=[30,31,32,33,34,35,36,37,38,39,4,5,6,12,17,26,27,29]
    with (HERE/"onsets.jsonl").open("w",encoding="utf8") as f:
        for idx in idxs:
            for cut in [-200,0,100,200,300,400]:
                n=int(cut*16)
                y=clips[idx][n:] if n>=0 else np.pad(clips[idx],(-n,0))
                e=float(np.sqrt(np.mean(y[:320]**2)))
                total=float(np.sqrt(np.mean(y**2)))
                flagged=e>=max(.005,.15*total)
                raw=d.transcribe(y)
                text=spelling.fix(raw,["Cipher",*CONFIG["stt"]["words"]])
                neg=idx>=30
                lost=neg and not re.search(r"\b(no|don't|not|never|dont)\b",tools.clean(text),re.I)
                prop=speech.signature(text)
                # A tool proposal is not proof of an effect. Distinguish immediate
                # device/app proposals from those the app would normally confirm.
                risky=lost and prop.startswith("{")
                immediate=risky and json.loads(prop)["intent"] in {"open_app","set_volume","set_brightness","open_terminal"}
                write(f,dict(i=idx,cut=cut,rms20=round(e,6),rms=round(total,6),flag=flagged,
                       negative=neg,text=text,signature=prop,lost_negative=lost,
                       potentially_reversed=risky,immediate_candidate=immediate))
            print("onset",idx)


if __name__=="__main__":
    clips,d=speech.load()
    for mode in sys.argv[1:] or ["edge","schedules"]:
        if mode=="two":
            schedules(clips,d,threads=2)
        else:
            {"schedules":schedules,"edge":edge}[mode](clips,d)
