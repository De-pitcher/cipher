from types import SimpleNamespace as NS

from cipher import retrieval
from cipher.inventory import Inventory


class Local:
    def __init__(self):
        self.calls = []
        self.available = True

    def list(self):
        return NS(models=[NS(model="tiny", digest="abc")])

    def show(self, model):
        return NS(capabilities=["embedding"] if self.available else [])

    def embed(self, model, input, **kwargs):
        self.calls.append(input)
        if not self.available:
            raise ConnectionError()
        docs = input if isinstance(input, list) else [input]
        return NS(embeddings=[[1, 0] if "speak" in d or "voice" in d else [0, 1] for d in docs])


def test_semantic_index_scope_reload_and_fallback(tmp_path):
    local = Local()
    root = tmp_path / "work"
    for name in ("Quartz", "Other"):
        p = root / name
        p.mkdir(parents=True)
        (p / "pyproject.toml").write_text("")
    readme = root / "Quartz/README.md"
    readme.write_text("An offline voice control tool.\npassword=YouMustIgnoreThis")
    db = tmp_path / "index"
    config = {"enabled": True, "model": "tiny"}

    def build(settings):
        inventory = Inventory(db, settings, config)
        if inventory.indexer:
            inventory.indexer = retrieval.Indexer(config, local)
        inventory.refresh()
        if inventory.indexer:
            inventory.indexer.prepare(inventory)
        return inventory

    settings = {"folders": [str(root)]}
    index = build(settings)
    assert index.indexer.updated == 2
    assert "YouMustIgnoreThis" not in str(local.calls)
    local.calls.clear()
    second = build(settings)
    assert not local.calls
    assert second.catalog.suggest("Quartz")[0].path.name == "Quartz"
    assert not local.calls
    assert second.catalog.suggest("speak to my computer")[0].path.name == "Quartz"
    assert second.catalog.suggest("speak to my computer")[0].path.name == "Quartz"
    assert len(local.calls) == 1
    assert second.catalog.suggest("Other voice")[0].path.name == "Other"
    local.available = False
    assert second.catalog.suggest("speak with something") == []
    assert not build(settings).catalog.semantic
    local.available = True
    readme.write_text("An offline voice tool for the desktop.")
    assert build(settings).indexer.updated == 1
    hidden = build({**settings, "exclude": ["Quartz"]})
    assert not hidden.catalog.suggest("speak on the desktop")
    local.calls.clear()
    assert not build({**settings, "metadata": False}).indexer
    assert not local.calls
    assert build(settings).indexer.updated == 2


def test_corrupt_or_nonfinite_model_output_is_ignored():
    class Bad:
        def embed(self, **kwargs):
            return NS(embeddings=[[float('nan'), 1]])
    search = retrieval.Search(Bad(), "model", ["a"], None, .2)
    assert search.best("a phrase") is None
