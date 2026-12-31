import argparse
import sqlite3

from cipher.app import Assistant
from cipher import cloud, knowledge, projects
from cipher.config import ROOT, CONFIG
from cipher.inventory import Inventory

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local offline voice assistant")
    parser.add_argument("--text", action="store_true", help="type instead of talking (no microphone)")
    parser.add_argument("--mute", action="store_true", help="print replies without speaking")
    parser.add_argument("--timings", action="store_true", help="report speech, routing and language model latency")
    parser.add_argument("--agent", action="store_true",
                        help="let the model look things up and use the computer's controls; automatic with a cloud model")
    inspection = parser.add_mutually_exclusive_group()
    inspection.add_argument("--inventory", choices=("list", "refresh", "members", "clear"),
                            help="manage the local project index")
    inspection.add_argument("--find", metavar="DESCRIPTION", help="search project names and metadata locally")
    inspection.add_argument("--profile", metavar="NAME", help="inspect the evidence behind a project description")
    args = parser.parse_args()
    if args.agent or cloud.configured():
        CONFIG.setdefault("routing", {}).update(agent=True, shadow=False)
    try:
        index = Inventory(ROOT / ".cipher" / "inventory.sqlite3", CONFIG["projects"], CONFIG.get("retrieval"))
    except (OSError, sqlite3.Error) as exc:
        if args.inventory or args.find or args.profile:
            parser.error(str(exc))
        print(f"[inventory] Falling back to direct discovery: {exc}")
        index = None
    if args.inventory or args.find or args.profile:
        if args.inventory == "clear":
            index.clear()
            print("Cleared the inventory. Discovery will rebuild it on the next run.")
            raise SystemExit
        index.refresh()
        catalog = index.catalog
        if index.indexer and (args.find or args.inventory == "refresh"):
            index.indexer.prepare(index)
            print(f"Search: {index.indexer.status}")
        selected = catalog.recent
        if args.inventory == "members":
            selected = [catalog.labels.get(path, projects.Project(f"{path.name} (hidden by nickname)", path))
                        for path in sorted(catalog.records)]
        if args.find:
            selected = catalog.suggest(args.find) or projects.find(args.find, catalog)
        if args.profile:
            selected = catalog.suggest(args.profile) or projects.find(args.profile, catalog)
            if not selected:
                parser.error("No matching project found.")
        if args.inventory != "refresh":
            for p in selected:
                record = catalog.records[p.path]
                print(f"{p.name}  |  {record.source}  |  {record.info.hint}  |  {p.path}")
                if args.profile and catalog.metadata_enabled:
                    print(knowledge.describe(catalog, [p]))
                    info = record.info
                    print(f"Evidence ({info.confidence} confidence)  |  {', '.join(info.evidence)}")
                    if info.docs:
                        print("Local documents  |  " + ", ".join(info.docs))
                    if info.shared:
                        print("Shared documents  |  " + ", ".join(info.shared))
                    if info.container:
                        print(f"Containing folder  |  {info.container}")
                    if p.path in catalog.variants:
                        print(f"Matching source  |  {catalog.variants[p.path]}")
                    if info.entrypoints or info.scripts:
                        print("Entry points or scripts  |  " + ", ".join((*info.entrypoints, *info.scripts)))
        print(f"{len(catalog.recent)} projects, {len(catalog.records)} entries including members, "
              f"{index.reparsed} metadata updates.")
        raise SystemExit
    projects._inventory = index
    if index:
        index.start()
    try:
        assistant = Assistant(mute=args.mute, use_mic=not args.text)
        assistant.timings = args.timings
        if args.text:
            assistant.run_text()
        else:
            assistant.run_voice()
    finally:
        if index:
            index.close()
