"""Probe lossy punctuation cleaning. Measure proposals only, never device changes."""
from lab import *
import re
from cipher import controller
from slots import normalize

# The policy under test only accepts unsigned, single values for absolute
# operations. It may ask about relative, fractional and non-English notation.
BAD = ["-5","−5","+5","minus five","negative five","1-2","1–2","1/2","1,5","1+2",
       "1|2","1&2","1×2","1;2","1:2","1.2.3","1 2","3..5",".5","~5","<5",">5",
       "5?6","5%6","5 to 6","5 or 6","5 no 6","five plus six","5-ish","- 5"]
GOOD = [("5",5),("five",5),("twenty-five",25),("25",25),("ninety nine",99),
        ("015",15),("1.0",1),("fifty",50),("twenty five",25),("100",100)]
# Shadow validator over the raw span supplied by the synthetic generator. No
# claim that extracting that span from arbitrary speech is solved.
NUMERIC = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?|[a-z]+(?:[ -][a-z]+)*)",re.I)

def run():
    with (HERE/"notation.jsonl").open("w",encoding="utf8") as f:
        for op,form,scale in [("set_timer","Set a timer for {} minutes.",60),
                ("set_volume","Set volume to {} percent.",1),("set_brightness","Set brightness to {} percent.",1)]:
            for number,v in [(t,None) for t in BAD]+GOOD:
                text=form.format(number)
                t=controller.inspect(text)
                plan=json.loads(t.candidates[0].encode()) if not t.refusal and t.candidates else None
                got=normalize(plan) if plan else None
                want=(op,v*scale) if v is not None else None
                candidate=got if NUMERIC.fullmatch(number) else None
                write(f,dict(text=text,raw=number,clean=t.words,expected=want,proposal=plan,
                    actual=got,shadow=candidate,correct=got==want,shadow_correct=candidate==want))
if __name__=="__main__":
    run()
