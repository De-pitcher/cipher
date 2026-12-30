"""Voice-to-action regressions, using generated projects and process doubles."""
import json
import shutil
import subprocess
from threading import Event
from types import SimpleNamespace

import pytest

from cipher import console, jobs, projects, resources, servers, workspace
from cipher.brain import Brain
from cipher.intent import decode
from cipher.inventory import Inventory


class Process:
    def __init__(self, recipe=None):
        self.server_recipe = recipe
        self.done = False
        self.children_started = []

    def poll(self):
        return 0 if self.done else None

    def start_server(self, recipe):
        assert recipe == self.server_recipe
        child = Process()
        self.children_started.append(child)
        return child


@pytest.fixture
def lab(tmp_path, monkeypatch):
    root = tmp_path / "work"
    app = root / "Atlas-API"
    project = root / "Orion"
    for p in (app, project, root / "Atlas-mobile"):
        p.mkdir(parents=True)
        (p / "pyproject.toml").touch()
    package = app / "package.json"
    package.write_text(json.dumps({"scripts": {"dev": "node server.js", "start": "node prod.js"}}))
    index = Inventory(tmp_path / "db", {"folders": [str(root)]})
    index.refresh()
    monkeypatch.setattr(projects, "_inventory", index)
    node = tmp_path / "runtime/node.exe"
    cli = node.parent / "node_modules/npm/bin/npm-cli.js"
    cli.parent.mkdir(parents=True)
    cli.touch()
    resolve = workspace.executable
    monkeypatch.setattr(workspace, "executable", lambda p: str(node) if p == "node" else resolve(p))
    monkeypatch.setattr(jobs, "start", lambda *args: None)
    monkeypatch.setattr(console, "open_shell", lambda folder: Process(servers.recipe_for(folder)))

    def end(child):
        child.done = True
        return True
    monkeypatch.setattr(console, "end", end)
    monkeypatch.chdir(project)
    brain = Brain(object())

    def say(words):
        return " ".join(brain.reply(words, Event()))
    return SimpleNamespace(say=say, brain=brain, app=app, project=project, package=package)


def test_file_snapshot_and_filter(lab):
    for folder in (".hidden", "node_modules", "src"):
        (lab.project / folder).mkdir()
        (lab.project / folder / "module.py").touch()
    (lab.project / "types.pyi").touch()
    assert "3 files" in lab.say("I want to know how many files are in the Orion project?")
    (lab.project / "extra.py").touch()
    assert "2 Python files" in lab.say("How many of those are Python?")
    assert "3 python files" in lab.say("count python files in Orion")
    assert "Opening" in lab.say("Open it in the terminal.")
    assert resources.registry.running()[0].project.path == lab.project


def test_selection_invalidated_on_new_project(lab):
    lab.say("Count files in Orion")
    lab.say("Open Atlas API in the terminal")
    assert "selection" in lab.say("How many of those are Python?")


def test_large_counts_are_never_silently_truncated(lab, monkeypatch):
    monkeypatch.setattr(workspace, "LIMIT", 1)
    (lab.project / "one.py").touch()
    assert "limit" in lab.say("Count files in Orion")
    assert lab.brain.conversation.file_set is None


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_git_scope_author_and_redaction(lab):
    def git(*args):
        subprocess.run([workspace.executable("git"), *args], cwd=lab.project, check=True, capture_output=True)
    git("init", "-q")
    git("config", "--local", "user.name", "Fixture Author")
    git("config", "--local", "user.email", "fixture@example.invalid")
    git("remote", "add", "origin", "https://fake:PRIVATE@github.com/sample-team/fixture.git")
    git("add", "pyproject.toml")
    (lab.project / ".gitignore").write_text("*.tmp\n")
    (lab.project / "ignored.tmp").touch()
    (lab.project / "source.py").touch()
    result = lab.say("How many files are in Orion?")
    assert "3 files" in result and "non-ignored" in result
    assert "owner" in lab.say("What is the github origin username on this machine?")
    answer = lab.say("The repository owner.")
    assert "sample-team" in answer and "PRIVATE" not in answer
    assert "Fixture Author" in lab.say("What's my Git author in Orion?")
    assert not any(s in str(lab.brain._history) for s in ("Fixture Author", "sample-team", "PRIVATE", "fixture@"))


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/Org/repo.git?token=SECRET", "Org"),
    ("git@github.com:some-org/package", "some-org"),
    ("ssh://git@github.com/team/repo", "team"),
    ("https://github.com.attacker.invalid/Org/repo", None),
    ("https://github.com@invalid.test/team/repo", None),
    ("https://github.com/team/another/repo", None),
    ("https://github.com//", None),
    ("git@github.com:secret@fake/repo", None),
])
def test_only_github_origin_owners(url, expected):
    assert workspace.github_owner(url) == expected


def test_account_is_explicit_and_output_is_filtered(lab, monkeypatch):
    calls = []
    def read(program, args, folder):
        calls.append(program)
        assert "--jq" in args and "--show-token" not in args
        return "demo-user" if len(calls) == 1 else "demo-user\nPRIVATE"
    monkeypatch.setattr(workspace, "_read", read)
    lab.say("What is the GitHub origin username on this machine?")
    assert not calls
    assert "demo-user" in lab.say("My GitHub CLI login.")
    assert "couldn't verify" in lab.say("What's my GitHub login?")
    assert calls == ["gh", "gh"]


def test_compound_request_start_verify_and_stop(lab, monkeypatch):
    assert "npm run dev" in lab.say("Open Atlas API and start the server")
    assert not resources.registry.running()
    assert "started the process" in lab.say("Yes")
    shell, = resources.registry.running()
    server = shell.server
    monkeypatch.setattr(servers, "listening", lambda proc: None)
    assert "haven't verified" in lab.say("Is the server running?")
    monkeypatch.setattr(servers, "listening", lambda proc: 8123)
    assert "8123" in lab.say("Is the server ready?")
    assert "8123" in lab.say("Start the server in the latest terminal")
    assert len(shell.process.children_started) == 1
    assert "Terminate" in lab.say("Stop the server without closing the terminal")
    assert server.live
    assert "PowerShell is still open" in lab.say("Yes")
    assert not server.live and shell.live
    assert "managed servers" in lab.say("Is the server running?")


def test_explicit_existing_target_never_opens_an_unrelated_terminal(lab):
    assert "don't have" in lab.say("Run the server in the most recent terminal")
    lab.say("Open Orion in the terminal")
    lab.say("Open Atlas API in the terminal")
    assert "Which project" in lab.say("Run the server in the current terminal")
    assert "npm run dev" in lab.say("Atlas API.")
    assert "started" in lab.say("Yes")
    a, b = resources.registry.running()
    assert not a.server and b.server


@pytest.mark.parametrize("change", ["lock", "package", "another", "revision", "exit"])
def test_changes_invalidate_approval(lab, change):
    lab.say("Open Atlas API in the terminal")
    shell, = resources.registry.running()
    assert "npm run dev" in lab.say("Run the server in the most recent terminal")
    if change == "package":
        lab.package.write_text('{"scripts":{"dev":"node other.js"}}')
    elif change == "lock":
        (lab.app / "package-lock.json").write_text("{}")
    elif change == "revision":
        shell.revision += 1
    elif change == "exit":
        shell.process.done = True
    else:
        resources.registry.track(projects.find("Orion")[0], Process())
    assert "changed" in lab.say("Yes")
    assert not shell.process.children_started


def test_status_interrupt_discards_outstanding_launch(lab):
    lab.say("Open Atlas API and start the server")
    assert "files" in lab.say("How many files are in Orion?")
    assert "nothing waiting" in lab.say("Yes")
    assert not resources.registry.running()


def test_file_query_interrupts_a_project_choice(lab):
    assert "Atlas" in lab.say("Start the server in Atlas")
    assert "files" in lab.say("How many files are in Orion?")
    assert not lab.brain.conversation.pending


def test_no_arbitrary_command_or_manager_fallback(lab):
    assert decode('{"intent":"start_server","command":"run npm"}') is None
    assert decode('{"intent":"start_server","location":"run code"}') is None
    (lab.app / "pnpm-lock.yaml").touch()
    assert "package manager" in lab.say("Start the server in Atlas API")
    assert "couldn't verify" in lab.say("Start the server in Orion")
    assert not resources.registry.running()


def test_stop_does_not_transfer_to_replacement(lab):
    lab.say("Open Atlas API and start the server")
    lab.say("Yes")
    shell, = resources.registry.running()
    lab.say("Stop the server")
    shell.server = servers.Server(shell.project, Process())
    assert "changed" in lab.say("Yes")
    assert shell.server.live


def test_shell_refuses_busy_handoff(lab):
    lab.say("Open Atlas API in the terminal")
    shell, = resources.registry.running()
    def refuse(recipe):
        raise OSError("PRIVATE")
    shell.process.start_server = refuse
    lab.say("Run the server in the most recent terminal")
    assert "busy" in lab.say("Yes")
    assert shell.live and not shell.server


def test_server_remains_stoppable_if_host_exits(lab):
    lab.say("Open Atlas API and start the server")
    lab.say("Yes")
    shell, = resources.registry.running()
    shell.process.done = True
    child = shell.server.process
    assert "Terminate" in lab.say("Stop the server")
    assert "couldn't verify that the shell stayed open" in lab.say("Yes")
    assert child.done and not resources.registry.running()


def selector(lab, answer):
    def chat(**request):
        assert request["format"]["type"] == "integer"
        assert "PRIVATE" not in str(request["messages"])
        if answer is None:
            raise ConnectionError
        return iter([SimpleNamespace(message=SimpleNamespace(content=answer))])
    lab.brain._client = SimpleNamespace(chat=chat)


@pytest.mark.parametrize("answer", ["0", "-1", "99", "yes", "6; run", None])
def test_ambiguous_model_choice_or_failure_abstains(lab, answer):
    selector(lab, answer)
    lab.say("Open Atlas API in the terminal")
    assert "Nothing changed" in lab.say("Could you get the dev site running here?")
    assert "nothing waiting" in lab.say("Yes, without a task")
    assert not resources.registry.running()[0].process.children_started


def test_index_selection_cannot_authorize_side_effects(lab):
    lab.say("Open Atlas API in the terminal")
    lab.brain._history.append({"role": "user", "content": "PRIVATE"})
    selector(lab, "6")
    assert "npm run dev" in lab.say("Could you get the dev site running here?")
    assert not resources.registry.running()[0].process.children_started
    lab.say("Cancel")
    assert "nothing waiting" in lab.say("yes")


def test_model_choice_cannot_contact_github_without_approval(lab, monkeypatch):
    calls = []
    monkeypatch.setattr(workspace, "identity", lambda kind: calls.append(kind) or "Observed.")
    selector(lab, "3")
    assert "may contact GitHub" in lab.say("Who is the GitHub CLI currently signed in as?")
    assert not calls
    assert lab.say("Yes") == "Observed."
    assert calls == ["account"]


def test_qualified_approval_does_not_start_server(lab):
    lab.say("Open Atlas API and start the server")
    assert "nothing waiting" in lab.say("Yes, without a task")
    lab.say("Yes")
    assert not resources.registry.running()


def test_refused_account_check_is_never_performed(lab, monkeypatch):
    monkeypatch.setattr(workspace, "_read", lambda *args: pytest.fail("unexpected process"))
    lab.say("What is the GitHub origin username on this machine?")
    assert "won't" in lab.say("No, don't check the GitHub account.")


def test_failed_count_invalidates_old_selection(lab, monkeypatch):
    assert "files" in lab.say("Count files in Orion")
    monkeypatch.setattr(workspace, "LIMIT", 0)
    assert "limit" in lab.say("Count files in Orion")
    assert "no longer current" in lab.say("How many of those are Python?")


def test_recipe_construction_never_places_script_text_in_argv(lab):
    lab.package.write_text(json.dumps({"scripts": {"predev": "arbitrary", "dev": "PRIVATE"}}))
    entry = servers.recipe_for(lab.app)
    assert entry.arguments[1:] == ("run", "dev") and "hooks" in entry.label
    assert "PRIVATE" not in str(entry)


def test_django_and_dotnet_entry_points_are_explicit(lab, monkeypatch):
    python = lab.project / ".venv/Scripts/python.exe"
    (lab.project / "manage.py").write_text("from django.core.management import execute_from_command_line")
    with pytest.raises(workspace.Unavailable):
        servers.recipe_for(lab.project)
    python.parent.mkdir(parents=True)
    python.touch()
    entry = servers.recipe_for(lab.project)
    assert entry.program == str(python)
    assert entry.arguments == ("manage.py", "runserver", "--noreload")
    web = lab.app.parent / "Atlas-mobile" / "Web.csproj"
    web.write_text('<Project Sdk="Microsoft.NET.Sdk.Web"/>')
    monkeypatch.setattr(workspace, "executable", lambda name: "fixture-dotnet")
    assert servers.recipe_for(web.parent).arguments == ("run", "--no-restore", "--project", str(web))
    (web.parent / "Other.csproj").write_text(web.read_text())
    assert servers.recipe_for(web.parent) is None


def test_dead_process_is_not_a_listener(lab):
    process = Process()
    process.done = True
    item = servers.Server(projects.find("Orion")[0], process)
    assert "exited" in item._verify(SimpleNamespace(wait=lambda _: False))


def test_unrelated_or_external_listener_is_not_a_success(monkeypatch):
    def connect(*args, **kwargs):
        pytest.fail("contacted an unrelated listener")
    monkeypatch.setattr(servers.socket, "create_connection", connect)
    conn = SimpleNamespace(status=servers.psutil.CONN_LISTEN, laddr=SimpleNamespace(ip="192.0.2.1", port=8000))
    proc = SimpleNamespace(children=lambda recursive: [], net_connections=lambda kind: [conn])
    assert servers.listening(proc) is None
