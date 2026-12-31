"""Evaluate argument integrity. Never call a tool or touch audio devices."""
from lab import *
from cipher import controller
from cipher.numbers import parse_duration,parse_level

# Current device level is synthetic and held fixed. Durations are in seconds.
def cases():
    for kind in ("volume","brightness"):
        for value,words in [(0,"zero"),(13,"thirteen"),(15,"fifteen"),(30,"thirty"),
                            (50,"fifty"),(60,"sixty"),(80,"eighty"),(100,"one hundred")]:
            for form in (str(value)+"%",words+" percent"):
                for phrase in (f"Set the {kind} to {form}", f"Could you put my {kind} at {form}?",
                               f"I'd like {form} {kind} please"):
                    yield "absolute",phrase,("set_"+kind,value)
            for phrase in (f"Don't change my {kind} to {value} percent",f"Set {kind} to {value} or 25",
                           f"Set {kind} to {words} percent then turn it off",
                           f"If I say set the {kind} to {value} percent what will you do?"):
                yield "decline",phrase,None
        for change,expect in (("up by fifteen",55),("down by 30",10),("up by 5 percent",45)):
            yield "relative",f"Turn the {kind} {change}",("set_"+kind,expect)
        for bad in ("120 percent","-5 percent","4.5 percent","one twenty","20 no make that 50"):
            yield "decline",f"Set the {kind} to {bad}",None
    for phrase,duration in (("fifteen minutes",900),("fifty minutes",3000),("15 minutes",900),
             ("50 minutes",3000),("half an hour",1800),("one hour twenty minutes",4800),
             ("1.5 hours",5400),("an hour and a half",5400),("90 seconds",90),("24 hours",86400)):
        for text in (f"Set a timer for {phrase}",f"Remind me in {phrase}",f"Let me know in {phrase}"):
            yield "duration",text,("set_timer",duration)
        for text in (f"Never start a timer for {phrase}",f"Start a timer for {phrase} or two hours",
                     f"Set a timer for {phrase} and open another terminal"):
            yield "decline",text,None
    for phrase in ("a minute minus 30","zero seconds","25 hours","a moment","-5 minutes","a few minutes"):
        yield "decline","Set a timer for "+phrase,None


def normalize(plan):
    op=plan["intent"]
    if op=="set_timer":
        v=parse_duration(plan.get("duration",""))
        return (op,v) if v is not None and 1<=v<=86400 else None
    if op in {"set_volume","set_brightness"}:
        v=parse_level(plan.get("change",""),40)
        if plan.get("change") in {"mute","unmute"}:
            v=plan["change"]
        return (op,v) if v is not None else None
    return (op,json.dumps(plan,sort_keys=True))


def canonical(signature):
    return normalize(json.loads(signature)) if signature.startswith("{") else signature


if __name__=="__main__":
    with (HERE/"slots.jsonl").open("w",encoding="utf8") as f:
        for group,text,want in cases():
            start=time.perf_counter()
            t=controller.inspect(text)
            plan=None if t.refusal or not t.candidates else json.loads(t.candidates[0].encode())
            got=normalize(plan) if plan else None
            write(f,dict(group=group,text=text,expected=want,proposal=plan,actual=got,
                         correct=got==want,ms=ms(start)))
