"""Measure actual discovery, cache startup, incremental refresh and lookup with temporary folders."""
import argparse
import statistics
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cipher.inventory import Inventory
from cipher.projects import find


def measure(label, func):
    start = time.perf_counter()
    result = func()
    print(f"{label}: {(time.perf_counter()-start)*1000:.1f} ms")
    return result


def run(root: Path, count: int):
    settings = {"folders": [str(root / "work")]}
    db = root / "bench.sqlite"
    paths = []
    for i in range(count):
        path = root / "work" / f"group{i % 17}" / f"orbit-{i}"
        path.mkdir(parents=True)
        if i % 2:
            (path / ".git").mkdir()
        (path / "package.json").write_text('{"dependencies":{"express":"^4"}}')
        (path / "README.md").write_text(f"Workspace {i}")
        paths.append(path)
    cold = Inventory(db, settings)
    measure("First scan", cold.refresh)
    assert len(cold.catalog.records) == cold.reparsed == count
    warm = measure("Open persisted index", lambda: Inventory(db, settings))
    assert len(warm.catalog.records) == count
    measure("Unchanged reconciliation", warm.refresh)
    assert warm.reparsed == 0
    (paths[-1] / "README.md").write_text("Updated invoices and order processing")
    measure("One changed manifest or README", warm.refresh)
    assert warm.reparsed == 1 and warm.catalog.search("invoices")[0].path == paths[-1]
    timings = []
    for i, path in enumerate(paths):
        start = time.perf_counter()
        found = find(f"orbit {i}", warm.catalog)
        timings.append((time.perf_counter() - start)*1000)
        assert len(found) == 1 and found[0].path == path
    print(f"{count} exact lookups, p95 {statistics.quantiles(timings, n=20)[18]:.3f} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=500)
    args = parser.parse_args()
    if not 2 <= args.count <= 10000:
        parser.error("Choose a count between 2 and 10000.")
    with TemporaryDirectory(prefix="cipher-inventory-") as folder:
        run(Path(folder), args.count)
