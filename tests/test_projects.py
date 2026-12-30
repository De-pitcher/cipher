import pytest

from cipher import config, projects
from cipher.config import CONFIG


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """Creates empty repositories, and makes tmp_path the only projects folder."""
    monkeypatch.setitem(CONFIG, "projects", {"folders": [str(tmp_path)], "nicknames": {}})

    def make(*names):
        for name in names:
            (tmp_path / name / ".git").mkdir(parents=True)
        return tmp_path
    return make


def found(said):
    return [p.path.name for p in projects.find(said)]


def test_finds_nested_repositories_but_nothing_inside_them(repos):
    root = repos("one", "github.com/owner/two", "one/vendor/inner", "node_modules/dep", ".cache/hidden", "a/b/c/deep")
    (root / "plain folder").mkdir()
    (root / "worktree").mkdir()
    (root / "worktree" / ".git").write_text("gitdir: elsewhere")
    assert sorted(p.path.name for p in projects.known()) == ["deep", "one", "two"]
    CONFIG["projects"]["max_depth"] = 3
    assert sorted(p.path.name for p in projects.known()) == ["one", "two"]


def test_a_listed_folder_may_itself_be_a_repository(repos):
    root = repos("", "inner")
    assert {p.path for p in projects.known()} == {root, root / "inner"}


def test_new_projects_need_no_restart_and_missing_folders_are_skipped(repos, tmp_path):
    CONFIG["projects"]["folders"].append(str(tmp_path / "missing"))
    assert found("shop") == []
    repos("shop")
    assert found("shop") == ["shop"]


@pytest.mark.parametrize("said, folder", [
    ("cipher", "cipher"), ("Cypher", "cipher"), ("cook book", "cookbook"),
    ("acme back end", "Acme-Shop-backend"), ("akme shop backend", "Acme-Shop-backend"),
    ("acme shop", "Acme-Shop"), ("dog walk", "PyDogWalk"), ("md to html", "md2html"),
])
def test_names_as_people_say_them(repos, said, folder):
    repos("cipher", "cookbook", "Acme-Shop", "Acme-Shop-backend", "PyDogWalk", "md2html")
    assert found(said) == [folder]


def test_a_name_that_fits_several_projects_finds_them_all(repos):
    repos("Acme-Shop", "Acme-Shop-backend", "cipher")
    assert sorted(found("shop")) == ["Acme-Shop", "Acme-Shop-backend"]


@pytest.mark.parametrize("said", ["", " ", "...", "banana", "powershell", "it", "the project"])
def test_anything_else_fits_nothing(repos, said):
    repos("cipher", "cookbook", "Acme-Shop")
    assert found(said) == []


@pytest.mark.parametrize("said", ["..", "../secret", "C:\\Windows", "cipher & calc", "cipher; calc"])
def test_only_known_folders_can_be_chosen(repos, said):
    root = repos("cipher")
    assert all(p.path == root / "cipher" for p in projects.find(said))


def test_nickname_wins_over_a_folder_that_sounds_the_same(repos):
    repos("shop-mobile", "flutter_shop_mobile")
    CONFIG["projects"]["nicknames"] = {"shop mobile": "flutter_shop_mobile", "gone": "deleted"}
    assert found("shop mobile") == found("mobile") == ["flutter_shop_mobile"]
    assert found("gone") == []


def test_same_name_in_two_places_is_told_apart_by_the_parent(repos):
    root = repos("mine/app", "work/app")
    assert projects.which(projects.find("app")) == "Which one: mine app or work app?"
    assert [p.path for p in projects.find("work app")] == [root / "work" / "app"]


def test_questions(repos):
    repos("Acme-Shop", "acme_shop", "acme-api", "acme-web", "acme-docs")
    options = projects.distinguish(projects.find("acme shop"))
    assert {p.name for p in options} == {"Acme dash Shop", "acme underscore shop"}
    assert projects.which(projects.distinguish(projects.find("acme"))).startswith("5 projects fit that")


def test_ambiguous_exact_name_keeps_related_projects_in_reach(repos):
    repos("Acme-POS", "acme_pos", "Acme-POS-backend", "acme-post", "other-backend")
    choices = projects.find("Acme P. O. S.")
    assert {p.path.name for p in choices} == {"Acme-POS", "acme_pos", "Acme-POS-backend"}
    options = projects.distinguish(choices)
    for reply, folder in [("the back end", "Acme-POS-backend"), ("the one with the dash", "Acme-POS"),
                          ("underscore", "acme_pos"), ("the second one", options[1].path.name)]:
        index, = projects.refine(reply, choices, options)
        assert options[index].path.name == folder


def test_capitals_are_kept_only_for_short_words(repos):
    repos("INVENTORY-POS")
    assert projects.known()[0].name == "inventory POS"


def test_local_config_is_merged_over_the_shared_one(tmp_path):
    (tmp_path / "config.toml").write_text("[a]\nx = 1\ny = [1]\n[a.b]\nz = 1\n")
    (tmp_path / "config.local.toml").write_text("[a]\ny = [2]\n[a.b]\nw = 2\n")
    assert config.load(tmp_path) == {"a": {"x": 1, "y": [2], "b": {"z": 1, "w": 2}}}


def test_a_bad_path_in_the_config_is_explained(tmp_path):
    (tmp_path / "config.toml").write_text('path = "C:\\Users\\me"\n')
    with pytest.raises(SystemExit, match="config.toml.*single quotes"):
        config.load(tmp_path)
