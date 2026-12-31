"""Stress the in-memory production name index with many colliding, synthetic repositories."""
from lab import *
from cipher import projects
from cipher.inventory import Record
from cipher.metadata import Metadata

BASE=["Cedar","Aurora","Marlin","Pioneer","Granite","Lilac","Lagoon","Violet","Forest","Sunrise"]
ROOT_PATH=Path("fixtures")
def build_catalog(n):
    paths=[ROOT_PATH/f"{name}-POS-{side}" for name in BASE for side in ("backend","frontend")]
    paths+=[ROOT_PATH/f"Vendor{j:04d}-POS-{side}" for j in range((n-len(paths))//2)
            for side in ("backend","frontend")]
    records={p:Record(ROOT_PATH,"workspace","package.json","",1,"",Metadata(kind="application")) for p in paths}
    start=time.perf_counter()
    snapshot=projects.Catalog(records,{"folders":[]})
    build=ms(start)
    assert len(snapshot)==n
    return snapshot,build

def experiment(n):
    snapshot,build=build_catalog(n)
    for i in range(2):
        for name in BASE:
            front=f"{name}-POS-frontend"
            back=f"{name}-POS-backend"
            for group,words,want in [
                ("exact",f"{name} POS backend",[back]),
                ("segmented",f"{name} P O S back end",[back]),
                ("family",f"{name} POS",[back,front]),
                ("refine",f"{name} POS",[back]),
                ("sound",f"{name} pause back end",[back]),
                ("typo",f"{name[:-1]}x POS backend",[back]),
                ("missing",f"{name} POS watch app",[])]:
                start=time.perf_counter()
                hits=projects.find(words,snapshot)
                if group=="refine":
                    idx=projects.refine("the back end",hits,projects.distinguish(hits))
                    hits=[hits[j] for j in idx]
                elapsed=ms(start)
                got=[p.path.name for p in hits]
                yield dict(size=n,build=build,repeat=i,group=group,text=words,expected=want,
                           got=got,correct=sorted(got)==sorted(want),ms=elapsed)

if __name__=="__main__":
    with (HERE/"inventory.jsonl").open("w",encoding="utf8") as f:
        for n in (50,1000,10000):
            for r in experiment(n):
                write(f,r)
            print(n,r["build"])
