"""Paired prototype for the fuzzy branch. Keep the original thresholds and tie-breaks."""
from lab import *
import numpy as np
from inventory import build_catalog, projects
from unittest.mock import patch

class Packed:
    def __init__(self,catalog):
        self.original=catalog
        self.order=sorted(catalog,key=lambda p:(p.path,p.name))
        ids={p:i for i,p in enumerate(self.order)}
        self.postings={g:np.fromiter((ids[p] for p in group),dtype=np.int32)
                       for g,group in catalog.grams.items()}
    def shortlist(self,words):
        if len(self.original)<=64:
            return self.original
        votes=np.zeros(len(self.order),dtype=np.int32)
        for term in projects._grams("".join(words)):
            ids=self.postings.get(term)
            if ids is not None:
                votes[ids]+=1
        # Stable sort preserves the original path/name tie break.
        order=np.argsort(-votes,kind="stable")[:64]
        return [self.order[i] for i in order if votes[i]]

def run():
    old=read("inventory.jsonl")
    with (HERE/"shortlist.jsonl").open("w",encoding="utf8") as f:
        for n in (50,1000,10000):
            with patch.object(projects.Catalog, "PACK_AT", n + 1, create=True):
                catalog,build=build_catalog(n)
            original=catalog.shortlist
            before=time.perf_counter()
            packed=Packed(catalog)
            extra=ms(before)
            size=sum(v.nbytes for v in packed.postings.values())
            cases=[r for r in old if r["size"]==n and r["repeat"]==0]
            for i,row in enumerate(cases):
                timings={}
                outputs={}
                pair=["original","packed"] if i%2==0 else ["packed","original"]
                for approach in pair:
                    catalog.shortlist=original if approach=="original" else packed.shortlist
                    start=time.perf_counter()
                    hits=projects.find(row["text"],catalog)
                    if row["group"]=="refine":
                        idx=projects.refine("the back end",hits,projects.distinguish(hits))
                        hits=[hits[j] for j in idx]
                    timings[approach]=ms(start)
                    outputs[approach]=[p.path.name for p in hits]
                same=outputs["packed"]==outputs["original"]==row["got"]
                write(f,dict(size=n,build=build,extra=extra,array_bytes=size,group=row["group"],
                             text=row["text"],same=same,**timings))
            print("paired",n,extra)
if __name__=="__main__":
    run()
