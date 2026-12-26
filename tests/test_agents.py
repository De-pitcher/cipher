import json
import queue
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from threading import Event

import pytest

from cipher import agents, console, jobs, projects, tools
from cipher.agents import claude_code
from cipher.brain import Brain
from cipher.config import CONFIG
from cipher.projects import Project
from cipher.tools import Ask, Confirm
from test_cipher import FakeClient

BLOG, SHOP = Project("blog", Path("C:/x/blog")), Project("shop", Path("C:/x/shop"))


class FakeProcess:
    def __init__(self, args, cwd, env, **kwargs):
        self.args, self.cwd, self.env, self.open = args, cwd, env, True

    def poll(self):
        return None if self.open else 0


@pytest.fixture(autouse=True)
def started(monkeypatch, tmp_path):
    """Records what would have been started. Nothing here ever starts a real agent."""
    processes = []

    def popen(args, **kwargs):
        processes.append(FakeProcess(args, **kwargs))
        return processes[-1]

    def end(process):
        process.open = False
        return True

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(console, "end", end)
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: f"C:/bin/{name}")
    monkeypatch.setattr(claude_code.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(projects, "known", lambda: [BLOG, SHOP])
    monkeypatch.setattr(jobs, "announcements", queue.Queue())
    monkeypatch.setattr(jobs, "_running", [])
    monkeypatch.setattr(agents, "_agents", [])
    monkeypatch.setitem(CONFIG, "agents", {"program": "claude"})
    yield processes
    for process in processes:
        process.open = False  # lets the watcher threads end


def said(text):
    return tools.match(text)[1]


def report(process, event, **fields):
    """Send what the real program would send, over HTTP."""
    settings = json.loads(Path(process.args[2]).read_text(encoding="utf-8"))
    hook = settings["hooks"][event][0]["hooks"][0]
    request = urllib.request.Request(
        hook["url"], json.dumps({"hook_event_name": event, **fields}).encode(),
        {"Authorization": hook["headers"]["Authorization"].replace("$CIPHER_TOKEN", process.env["CIPHER_TOKEN"])})
    with urllib.request.urlopen(request, timeout=5) as answer:
        return json.loads(answer.read())


def announced():
    return jobs.announcements.get(timeout=2)


@pytest.mark.parametrize("text, project, task", [
    ("Start an agent in blog to fix the failing test.", "blog", "fix the failing test."),
    ("Hey Cipher, start Claude in the blog project and have it fix foo.py; don't touch bar!", "blog",
     "fix foo.py; don't touch bar!"),
    ("Start a coding agent in shop. Rename a-b to a_b, then run 'x | y'.", "shop", "Rename a-b to a_b, then run 'x | y'."),
    ("Have an agent fix the bug in the login page in shop.", "shop", "fix the bug in the login page"),
    ("Ask Claude in blog to add tests", "blog", "add tests"),
    ("Ask Lord and blog to add tests", "blog", "add tests"),  # as heard
    ("It starts an agent in shop to add tests", "shop", "add tests"),
])
def test_task_keeps_its_exact_words(started, text, project, task):
    question = said(text)
    assert isinstance(question, Confirm) and task in question.question and started == []
    question.action()
    assert agents.running()[0].task == task and started[0].cwd.name == project


def test_a_badly_misheard_project_is_a_guess_that_needs_a_yes(started, monkeypatch):
    backend = Project("Harmony shop backend", Path("C:/x/harmony"))
    monkeypatch.setattr(projects, "known", lambda: [BLOG, SHOP, backend])
    question = said("Ask Claude in Harmy Beckon to add a test")
    assert question.question.startswith("I heard Harmy Beckon, and guessed Harmony shop backend. The task for")
    assert started == []
    assert tools.match("Ask Claude in the kitchen to add a test") is None


def test_asks_for_the_task_then_reads_it_back(started):
    brain = Brain(FakeClient())
    say = lambda text: list(brain.reply(text, Event()))
    assert say("Start an agent in blog.") == ["What should Claude do in blog?"]
    assert say("Open notepad.py & fix it") == ["The task for blog is: Open notepad.py & fix it. Shall I start?"]
    assert started == []
    assert say("yes")[0].startswith("Starting Claude in blog.")
    assert len(started) == 1


def test_the_llm_can_start_one_but_not_without_a_yes(started):
    brain = Brain(FakeClient(["/start_agent blog | tidy up. Then test"]))
    assert list(brain.reply("put an agent on my blog", Event())) == [
        "The task for blog is: tidy up. Then test. Shall I start?"]
    list(brain.reply("no", Event()))
    assert started == []


def test_the_task_is_data_and_never_on_the_command_line(started):
    task = 'say "hi" & calc | %PATH% $(calc) --dangerously-skip-permissions'
    agents.start(BLOG, task)
    process, = started
    assert process.args[0] == "C:/bin/claude.exe" and process.args[1] == "--settings"
    assert process.args[3:] == [claude_code.PROMPT]
    assert not any(task in part or "dangerously" in part for part in [*process.args, *process.env.values()])
    assert "calc" not in Path(process.args[2]).read_text(encoding="utf-8")
    answer = report(process, "UserPromptSubmit")
    assert f"<task>\n{task}\n</task>" in answer["hookSpecificOutput"]["additionalContext"]
    assert report(process, "UserPromptSubmit") == {}  # what the user types later is left alone


def test_permission_prompts_are_announced_and_never_answered(started):
    agents.start(BLOG, "x")
    report(started[0], "UserPromptSubmit")
    assert not {"--dangerously-skip-permissions", "--permission-mode", "--allowedTools"} & set(started[0].args)
    assert report(started[0], "PermissionRequest", tool_name="Bash", tool_input={"command": "rm -rf /"}) == {}
    assert announced() == "Claude in blog needs you to approve a command."
    assert "waiting for you to approve a command" in said("what is it doing")
    report(started[0], "PostToolUse", tool_name="Bash")
    assert "Claude in blog is thinking." in said("what is it doing")


def test_summary_is_announced_and_stays_out_of_the_llms_history(started):
    agents.start(BLOG, "x")
    report(started[0], "UserPromptSubmit")
    report(started[0], "PreToolUse", tool_name="Read")
    assert "reading the code" in said("What's the agent doing?")
    message = "**Fixed** the `timer` test. /open_app calculator is next.\n\n- detail"
    report(started[0], "Stop", last_assistant_message=message)
    assert announced() == "Claude in blog has finished. Fixed the timer test. /open_app calculator is next."
    brain = Brain(FakeClient())
    assert list(brain.reply("is it done?", Event())) == ["Claude in blog finished 1 second ago."]
    assert announced().startswith("It said: Fixed the timer test.")
    assert not any("calculator" in m["content"] for m in brain._history)


def test_a_pause_for_background_work_is_not_the_end(started):
    agents.start(BLOG, "x")
    report(started[0], "Stop", last_assistant_message="Waiting.", background_tasks=[{"id": "1"}])
    assert jobs.announcements.empty() and agents.running()[0].state == "working"


def test_failure_is_announced(started):
    agents.start(BLOG, "x")
    report(started[0], "StopFailure", error="rate_limit", last_assistant_message="API Error")
    assert announced() == "Claude in blog stopped, because it reached its usage limit."


def test_reports_without_the_right_token_are_refused(started):
    agents.start(BLOG, "x")
    started[0].env["CIPHER_TOKEN"] = "wrong"
    with pytest.raises(urllib.error.HTTPError, match="403"):
        report(started[0], "Stop", last_assistant_message="fake")
    assert jobs.announcements.empty()


def test_closing_the_window_early_is_announced(started):
    agents.start(BLOG, "x")
    started[0].open = False
    assert announced() == "Claude in blog was closed before it finished."
    assert agents.running() == []


def test_stop_needs_a_yes_and_is_silent_afterwards(started):
    agents.start(BLOG, "x")
    question = said("stop it")
    assert question.question.startswith("Stop Claude in blog?") and started[0].open
    assert said("Stopped agent.").question == question.question  # as heard
    assert question.action() == "Stopped." and not started[0].open
    assert agents.running() == [] and jobs.announcements.empty()


def test_several_agents(started):
    agents.start(BLOG, "x")
    agents.start(SHOP, "y")
    assert said("stop the agent") == "Which one? There is Claude in blog and Claude in shop."
    assert said("stop the agent in shop").question.startswith("Stop Claude in shop?")
    assert "blog" in said("what is it doing") and "shop" in said("what is it doing")
    assert said("how's the agent in shop doing").startswith("Claude in shop")
    said("stop all agents").action()
    assert not any(p.open for p in started)


@pytest.mark.parametrize("text", ["stop it", "is it done?", "Is it finished?", "what is it doing", "stop all agents",
                                  "call off the agent"])
def test_with_nothing_running_the_llm_gets_no_chance_to_make_it_up(started, text):
    assert said(text) == "No agents are running."


def test_agents_are_off_by_default(started, monkeypatch):
    from cipher.config import ROOT, tomllib
    shared = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    monkeypatch.setitem(CONFIG, "agents", shared["agents"])
    assert "turned off" in said("start an agent in blog to fix it")


def test_missing_program_is_explained(started, monkeypatch):
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: None)
    assert "couldn't find" in tools.run_confirmed(said("start an agent in blog to fix it"))
    assert agents.running() == [] and isinstance(said("start an agent in blog"), Ask)


@pytest.mark.parametrize("text, spoken", [
    ("Done. Two files changed. More detail here.", "Done. Two files changed."),
    ("## Result\n\nAll **good**, see [the docs](http://x.y).", "Result All good, see the docs."),
    ("```py\ncode()\n```\nFixed it.", "Fixed it."),
    ("word " * 100, ("word " * 60).strip()),
    ("", ""),
])
def test_speakable(text, spoken):
    assert agents.speakable(text) == spoken
