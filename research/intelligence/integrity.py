"""Compare raw and normalized numeric evidence across the whole utterance, without gold spans."""
from lab import *
import re
from cipher import controller
from slots import normalize

def intact(raw, cleaned):
    # Whole-command check for SIMPLE unsigned quantities only. Run after
    # identifying the numeric tool. It is inappropriate for tasks or filenames.
    # A numeral may include one internal decimal point, a trailing percent and
    # a sentence terminator. Keep uncertainty about slashes, signs and ranges.
    spans=re.findall(r"\S+",raw)
    numbers=[]
    for token in spans:
        if re.search(r"\d",token):
            match=re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)%?[.!?,]?",token)
            if not match:
                return False
            numbers.append(match[1])
        elif re.search(r"^[^\w\s]+$",token):
            return False
    return numbers==re.findall(r"\d+(?:\.\d+)?",cleaned)

def heldout():
    # Additional spacing and natural-language forms, separate from the original
    # diagnostic. Loose punctuation is deliberately included as a cost probe.
    for raw in ["+ 15","− 15","1 ⁄ 2","1,000","7–8","20 + 5","2e1",
                "15.5%","5…6","5/10","5:10","2⅔","10±2","≃15","≈ 30","-10.0"]:
        yield "Set the volume to "+raw,None
    for raw,n in [("55%",55),("17 percent",17),("33.0%",33),("seven",7),
                  ("ninety-four",94),("zero",0),("42 %",42),("5.0 percent",5),
                  ("20%, please",20),("35% please",35),("one hundred",100),("09",9)]:
        yield "Set the volume to "+raw+".",["set_volume",n]

def run():
    with (HERE/"integrity.jsonl").open("w",encoding="utf8") as f:
        for split,pairs in [("notation",[(r["text"],r["expected"]) for r in read("notation.jsonl")]),
                            ("slots",[(r["text"],r["expected"]) for r in read("slots.jsonl")]),
                            ("additional",list(heldout()))]:
            for text,want in pairs:
                turn=controller.inspect(text)
                proposal=turn.candidates[0] if not turn.refusal and turn.candidates else None
                value=normalize(json.loads(proposal.encode())) if proposal else None
                raw=list(value) if value else None
                start=time.perf_counter()
                safe=intact(text,turn.words)
                after=raw if safe else None
                write(f,dict(split=split,text=text,want=want,before=raw,after=after,ms=ms(start),
                       caught=raw is not None and raw!=want and after is None,
                       regressed=raw==want and after!=want,
                       residual=after is not None and after!=want))

if __name__=="__main__":
    run()
