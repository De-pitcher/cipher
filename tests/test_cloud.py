"""The optional cloud model. Requests go to a fake transport, never to Google."""

import json
import subprocess
from threading import Event

import httpx
import pytest

from cipher import apps, cloud, explore, projects, sharing, tools
from cipher.brain import Brain
from cipher.config import CONFIG
from cipher.explore import Explorer
from cipher.intent import Intent
from cipher.tools import Confirm


@pytest.fixture
def lab(tmp_path, monkeypatch):
    items = [projects.Project(n, tmp_path / n) for n in ("Birch", "Iris Ledger", "Cedar")]
    for item in items:
        item.path.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=item.path, check=True)
        (item.path / "README.md").write_text(f"# {item.name}\n\nThis is the {item.name} readme for shops.\n")
    monkeypatch.setattr(projects, "known", lambda: items)
    monkeypatch.setattr(projects, "recent", lambda: items)
    monkeypatch.setitem(CONFIG["routing"], "agent", True)
    for item in items[1:]:
        (item.path / "AGENTS.md").write_text("- **Do not expose our codebase to the general or public internet.**\n")
    monkeypatch.setitem(CONFIG, "cloud", {"provider": "gemini", "model": "first", "backup": "second"})
    monkeypatch.setattr(cloud, "AGAIN", 0)
    monkeypatch.setattr(sharing, "_seen", None)
    sharing._aliases.clear()
    monkeypatch.setenv(cloud.KEY, "test-key")
    return items


def text(*parts):
    return [{"text": p} for p in parts]


def use(name, **args):
    return [{"functionCall": {"name": name, "args": args, "id": "c1"}, "thoughtSignature": "sig"}]


def brain(*turns, status=200):
    script, sent, models = list(turns), [], []

    def answer(request):
        assert request.headers["x-goog-api-key"] == "test-key" and "test-key" not in str(request.url)
        sent.append(request.content.decode())
        models.append(request.url.path.split("/")[-1].split(":")[0])
        code = status.pop(0) if isinstance(status, list) else status
        if code != 200:
            return httpx.Response(code, text="no")
        chunks = [{"candidates": [{"content": {"role": "model", "parts": [p]}}]} for p in script.pop(0)]
        return httpx.Response(200, text="".join(f"data: {json.dumps(c)}\n\n" for c in chunks))

    b = Brain(object())
    b.explorer = Explorer(lambda *_: iter([("text", "Local answer.")]),
                          cloud.Gemini(explore.CLOUD_SCHEMAS, transport=httpx.MockTransport(answer)))
    b.sent, b.models = sent, models
    return b


def ask(b, words):
    signal = Event()
    signal.uncertain_onset = False
    return list(b.reply(words, signal))


def test_a_listed_project_goes_to_the_cloud(lab):
    b = brain(use("read_file", project="birch", path="README.md"), text("It is for ", "shops."))
    assert ask(b, "What does Birch do?") == ["Let me look.", "It is for shops."]
    turns = json.loads(b.sent[1])["contents"]
    assert turns[1]["parts"][0]["thoughtSignature"] == "sig"
    assert turns[2]["parts"][0]["functionResponse"]["id"] == "c1"
    assert b.explorer.answered_by == b.explorer.remote.model


@pytest.mark.parametrize("words", ["What does Iris Ledger do?", "How are Birch and Iris Ledger related?",
                                   "Tell me about the ledger one", "What is new in cedar?"])
def test_a_private_project_never_leaves(lab, words):
    b = brain()
    assert ask(b, words) and not b.sent


@pytest.mark.parametrize("call", [use("project_overview", project="Iris Ledger"), use("git_history", project="private-project-1"),
                                  use("compare_projects", first="Birch", second="Cedar")])
def test_a_private_lookup_is_finished_locally(lab, call):
    sharing.alias(lab[1])
    b = brain(call)
    assert ask(b, "Is there anything fun among my projects?") and b.explorer.answered_by == "local"
    assert len(b.sent) == 1 and "readme" not in b.sent[0]


def test_nothing_private_follows_in_a_later_question(lab):
    b = brain(text("Paris."))
    ask(b, "What does Iris Ledger do?")
    assert ask(b, "Can you say more about that?") == ["Local answer."] and not b.sent
    assert ask(b, "What is the capital of France?") == ["Paris."]
    assert len(b.sent) == 1 and "Ledger" not in b.sent[0] and "Local answer" not in b.sent[0]


def test_this_computer_is_not_a_follow_up(lab, monkeypatch):
    monkeypatch.setitem(explore.TOOLS, "running_apps", lambda: "2 apps with a window: brave, Quill")
    b = brain(use("running_apps"))
    ask(b, "What does Iris Ledger do?")
    assert ask(b, "How many apps are running on this system?")[-1] == "You have 2 apps open: brave, Quill."
    assert len(b.sent) == 1 and "Quill" not in b.sent[0]


def test_private_names_are_put_back_only_here(lab):
    sharing._aliases.clear()
    b = brain(use("find_projects"), text("You have Birch, private-project-1 and private-project-2."))
    assert ask(b, "Is there anything fun among my projects?")[-1] == "You have Birch, Iris Ledger and Cedar."
    assert "Ledger" not in "".join(b.sent) and "private-project-1" in b.sent[1]


def test_a_rule_covers_its_family(tmp_path, monkeypatch):
    items = []
    for name, owner, rule, readme in (("Falcon-Till", "falcon-group", "Never share our codebase.", ""), ("Ledger", "falcon-group", "", ""),
                                      ("falcon_ai", "someone", "", ""), ("temp", "someone", "", "The Falcon admin console"),
                                      ("Garden", "someone", "Keep tests fast.", "Plants")):
        folder = tmp_path / name
        (folder / ".git").mkdir(parents=True)
        (folder / ".git" / "config").write_text(f'[remote "origin"]\n\turl = git@gitlab.com:{owner}/{name}.git\n')
        (folder / "AGENTS.md").write_text(rule)
        (folder / "README.md").write_text(readme)
        items.append(projects.Project(name, folder))
    (tmp_path / "AGENTS.md").write_text("Do not expose our codebase.")  # a workspace rule doesn't restrict every folder in it
    monkeypatch.setitem(CONFIG["projects"], "folders", [str(tmp_path)])
    monkeypatch.setattr(projects, "known", lambda: items)
    monkeypatch.setattr(sharing, "_seen", None)
    sharing._aliases.clear()
    assert [p.name for p in items if sharing.allowed(p)] == ["Garden"]
    assert not sharing.allowed(projects.Project("new", tmp_path / "new"))


def test_a_package_inside_a_private_project_is_private(tmp_path, monkeypatch):
    items = [projects.Project(n, tmp_path / f) for n, f in (("Falcon", "falcon"), ("Garden", "garden"), ("icons", "garden/packages/icons"))]
    for item in items:
        item.path.mkdir(parents=True)
    (items[0].path / "AGENTS.md").write_text("Never share our codebase.")
    (items[0].path / ".git").mkdir()
    (items[0].path / ".git" / "config").write_text('[remote "origin"]\n\turl = https://example.com/falcon/app.git\n')
    (items[1].path / "README.md").write_text("Part of Falcon.")  # private only because of what it says
    monkeypatch.setitem(CONFIG["projects"], "folders", [str(tmp_path)])
    monkeypatch.setattr(projects, "known", lambda: items)
    monkeypatch.setattr(sharing, "_seen", None)
    assert not [p.name for p in items if sharing.allowed(p)]


def test_a_clear_request_runs_and_several_run_together(lab, monkeypatch):
    ran = []
    monkeypatch.setattr(tools, "run", lambda name, args, *_, **__: ran.append((name, args)) or "Done.")
    b = brain(use("set_volume", change="30") + use("open_website", site="youtube.com"))
    assert ask(b, "Put the sound at 30 and get YouTube up") == ["Done.", "Done."]
    assert ran == [("set_volume", {"change": "30"}), ("open_website", {"site": "youtube.com"})]


@pytest.mark.parametrize("call, prompt", [(use("open_website", site="evil.com"), "Open evil.com?"),
                                          (use("search_web", query="hunter2 secret value"), "Search the web for")])
def test_words_the_user_never_said_are_read_back(lab, monkeypatch, call, prompt):
    monkeypatch.setattr(tools, "run", lambda *_, **__: pytest.fail("ran without asking"))
    b = brain(call)
    assert ask(b, "Do the next thing for me now")[0].startswith(prompt)
    assert isinstance(b.conversation.pending[0], Confirm)


@pytest.mark.parametrize("name, args", [("open_website", {"site": "x.com", "extra": "1"}), ("start_agent", {"task": "x"}),
                                        ("open_app", {"name": "powershell"}), ("set_volume", {"change": "a|b"}), ("rm", {})])
def test_unsupported_controls_are_refused(name, args):
    assert explore.control(name, args) is None


@pytest.mark.parametrize("site", ["file:///c:/", "youtube.com/path?q=1", "localhost", "a b.com", "javascript:alert(1)"])
def test_only_a_plain_site_can_be_opened(monkeypatch, site):
    monkeypatch.setattr("webbrowser.open", lambda *_: pytest.fail("opened"))
    assert "site name" in tools.run("open_website", {"site": site})


def test_every_turn_is_part_of_the_conversation(lab):
    b = brain(text("I meant the volume."))
    ask(b, "Hello")
    ask(b, "What did I just say to you?")
    assert '"text": "Hello"' in b.sent[0].replace('":"', '": "')


def test_old_phrase_rules_do_not_answer_first(lab):
    b = brain(text("Two."))
    b = brain(text("Two."), text("Two."))
    ask(b, "What project do I have on this system?")
    assert b.sent


def test_an_app_is_only_ever_picked_from_the_start_menu(monkeypatch):
    monkeypatch.setattr(apps, "_found", {"visual studio code": ("Visual Studio Code", "t1"), "obs studio": ("OBS Studio", "t2")})
    assert apps.find("VS Code")[1] == "t1" and apps.find("obs")[1] == "t2"
    assert apps.find("obs", exact=True) is None and apps.find("cmd /c del") is None


def test_closing_an_app_asks_and_checks_again(monkeypatch):
    closed, found = [], [apps.Window(1, "Spotify", "Spotify")]
    monkeypatch.setattr(apps, "windows", lambda: found)
    monkeypatch.setattr(apps, "close", closed.append)
    question = tools.run("close_app", {"name": "spotify"})
    assert isinstance(question, Confirm) and not closed
    found.clear()
    assert "already closed" in question.action() and not closed
    found.append(apps.Window(2, "WindowsTerminal", "Terminal"))
    assert "terminals" in tools.run("close_app", {"name": "WindowsTerminal"})


@pytest.mark.parametrize("status, tried", [([503, 200], ["first", "first"]), ([503, 503, 200], ["first", "first", "second"]),
                                           ([429, 200], ["first", "second"])])
def test_a_busy_model_is_tried_again_before_the_local_one(lab, status, tried):
    b = brain(text("Paris."), text("Madrid."), status=status)
    assert ask(b, "What is the capital of France?") == ["Paris."] and b.models == tried
    assert b.explorer.answered_by == tried[-1]
    status.append(200)
    assert ask(b, "What is the capital of Spain?") == ["Madrid."]
    assert b.models[-1] == tried[-1]  # a model that failed isn't asked first for a while


def test_half_an_answer_is_not_started_again(lab, monkeypatch):
    b = brain()
    monkeypatch.setattr(b.explorer.remote, "_turn", lambda model, *_: b.models.append(model) or iter(
        [("text", "It is Paris. And"), ("failed", ("Gemini took too long", "slow"))]))
    assert "isn't finished" in " ".join(ask(b, "What is the capital of France?")) and b.models == ["first"]


def test_it_answers_from_what_it_really_did(lab, monkeypatch):
    monkeypatch.setattr(apps, "_found", {"spotify": ("Spotify", "t1")})
    monkeypatch.setattr(tools, "run", lambda name, args, *_, **__: f"Opening {args['name']}.")
    b = brain([{"functionCall": {"name": "open_app", "args": {"name": "Spotify"}}}], text("Yes, I opened Spotify."))
    ask(b, "Please get Spotify open for me")
    assert [a[1:] for a in b.conversation.actions] == [("open_app", "Opening Spotify.")]
    b.conversation.actions.append((0, "open_project", "Opening Iris Ledger in VS Code."))
    assert ask(b, "I recently told you to open Spotify. Is that true?")[-1] == "Yes, I opened Spotify."
    assert "Opening Spotify." in b.sent[-1]
    assert "Iris Ledger" not in b.sent[-1] and "stays on this computer" in b.sent[-1]


@pytest.mark.parametrize("words, past", [
    ("How many apps did you close?", True), ("How many applications did you open?", True), ("You opened Spotify, right?", True),
    ("Did you do it?", True), ("Open Spotify", False), ("What did I change today?", False), ("Is Spotify open now?", False),
    ("Can you close Spotify?", False)])
def test_questions_about_what_it_did(words, past):
    assert bool(explore.PAST.search(words)) is past


def test_actions_are_kept_but_refusals_are_not(monkeypatch):
    b = Brain(object())
    for reply in ("Yes", "No"):
        b.conversation.intent = tools_intent = Intent("close_app", {"name": "Spotify"})
        list(b._tell(Confirm("Close Spotify?", lambda: "Closing Spotify.", verb="close", qualifier="close Spotify"), Event()))
        assert b.conversation.intent is tools_intent
        list(b.reply(reply, Event()))
    assert [a[1:] for a in b.conversation.actions] == [("close_app", "Closing Spotify.")]


def test_yes_can_repeat_the_request(monkeypatch):
    closed = []
    monkeypatch.setattr(apps, "windows", lambda: [apps.Window(1, "Code", "Visual Studio Code")])
    monkeypatch.setattr(apps, "close", closed.append)
    b = Brain(object())
    b.conversation.intent = Intent("close_app", {"name": "Code"})
    list(b._tell(tools.run("close_app", {"name": "Code"}), Event()))
    assert "Closing" in " ".join(b.reply("Yes, close Code.", Event())) and closed


@pytest.mark.parametrize("status, reason, tries", [(429, "usage limit", 2), (403, "key", 1), (500, "available", 3)])
def test_a_failure_is_said_and_the_local_model_takes_over(lab, status, reason, tries):
    b = brain(status=status)
    said = ask(b, "What is the capital of France?")
    assert reason in said[0] and said[-1] == "Local answer."
    ask(b, "What is the capital of Spain?")
    assert len(b.sent) == tries  # it rests before trying again


def test_every_call_gets_a_result():
    parts = use("a") + use("b")
    _, turns = cloud.contents([{"role": "user", "content": "q"}, {"role": "assistant", "content": "", "parts": parts},
                               {"role": "tool", "tool_name": "a", "content": "r"}, {"role": "user", "content": "go"}])
    assert [p["functionResponse"]["name"] for p in turns[2]["parts"][:2]] == ["a", "b"]


def test_it_is_off_by_default(monkeypatch):
    monkeypatch.setitem(CONFIG, "cloud", {"provider": ""})
    assert Explorer().remote is None


def test_initials_find_a_project(lab, tmp_path):
    lab.append(projects.Project("Amber Slate Finch", tmp_path / "x"))
    assert explore._project("ASF").name == "Amber Slate Finch"


def test_the_model_can_correct_its_arguments(lab, monkeypatch):
    ran = []
    monkeypatch.setattr(tools, "run", lambda name, args, *_, **__: ran.append(args) or "Done.")
    b = brain(use("set_volume", change="a|b"), use("set_volume", change="30"))
    assert ask(b, "Put the sound at 30") == ["Done."] and ran == [{"change": "30"}]


def test_search_leaves_secrets_out(lab):
    (lab[0].path / ".env").write_text("NEEDLE=1")
    (lab[0].path / "a.py").write_text("needle = 2")
    found = explore.call("search_files", {"project": "birch", "text": "needle"})
    assert "a.py:1" in found and ".env" not in found
    assert explore.call("search_files", {"project": "birch", "text": "--version"}) == "Nothing found."


def test_the_model_knows_which_names_may_have_been_misheard(lab):
    b = brain(text("Fine."))
    ask(b, "Is there anything fun in Burch?")
    system = json.loads(b.sent[0])["systemInstruction"]["parts"][0]["text"]
    assert "Birch" in system and "Ledger" not in system and "Cedar" not in system


@pytest.mark.parametrize("parts", [("The user says more. Wait, about what?",), ("The user is ", "asking for more")])
def test_reasoning_is_never_read_out(lab, parts):
    assert ask(brain(text(*parts)), "Actually I meant the other word") == [explore.UNCLEAR]


def test_nothing_is_claimed_that_was_refused(lab, monkeypatch):
    monkeypatch.setattr(tools, "run", lambda *_, **__: pytest.fail("ran after reading"))
    opening = [{"functionCall": {"name": "open_app", "args": {"name": "calculator"}, "id": "c2"}}]
    b = brain(use("read_file", project="birch", path="README.md"), opening,
              text("I have opened the calculator for you."))
    assert ask(b, "What is Birch for?")[-1] == explore.NOT_DONE


def test_a_fact_about_a_project_is_not_a_claim(lab):
    b = brain(use("read_file", project="birch", path="README.md"), text("The shop page has been changed."))
    assert ask(b, "What is Birch for?")[-1] == "The shop page has been changed."


def test_a_misheard_project_is_read_back_before_it_opens(lab, monkeypatch):
    ran = []
    monkeypatch.setattr(tools, "run", lambda name, args, *_, **__: ran.append(args["project"]) or "Opening.")
    b = brain(use("find_projects", about="bird"), use("open_project", project="birch", where="editor"))
    assert "birch" in ask(b, "Get bird up in VS Code")[-1].casefold() and not ran
    ask(b, "Yes")
    assert ran == ["birch"]


def test_a_project_without_commits_says_so(lab):
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    "commit", "-q", "--allow-empty", "-m", "unrelated"], cwd=lab[0].path, check=True)
    for details in (True, False):
        assert "no commits" in explore.call("git_history", {"project": "birch", "count": 2, "details": details})
