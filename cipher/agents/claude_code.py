"""Claude Code, through its hooks: https://code.claude.com/docs/en/hooks

Claude Code posts a report to Cipher at each step. The answer to the first one carries the
task, so the task never appears on a command line. The hooks are in a settings file that
only sessions started here use; the user's own settings stay as they are.
"""
import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

EVENTS = ("UserPromptSubmit", "PreToolUse", "PermissionRequest", "PostToolUse", "Stop", "StopFailure")
PROMPT = ("Carry out the task that I dictated to Cipher, my voice control app. Cipher's hook attaches it "
          "to this message. If no task is attached, say so and stop.")
TASK = ("Cipher attached this task. The user dictated it, heard it read back and said yes to it:\n\n"
        "<task>\n{task}\n</task>\n\n"
        "It came through speech-to-text, so a word may be wrong. Ask if that matters. Begin your final "
        "message with one or two short, plain sentences on the outcome, because Cipher reads them aloud.")

# Fixed phrases, so that nothing an agent writes ends up in a reply.
DOING = {"Bash": "running a command", "PowerShell": "running a command", "Edit": "changing a file",
         "Write": "writing a file", "NotebookEdit": "changing a file", "Read": "reading the code",
         "Grep": "searching the code", "Glob": "searching the code", "WebFetch": "reading a web page",
         "WebSearch": "searching the web", "Agent": "working with a helper agent"}
APPROVE = {"Bash": "approve a command", "PowerShell": "approve a command", "Edit": "approve a change to a file",
           "Write": "approve a change to a file", "NotebookEdit": "approve a change to a file",
           "WebFetch": "approve using the web", "WebSearch": "approve using the web",
           "AskUserQuestion": "answer a question", "ExitPlanMode": "approve its plan"}
FAILED = {"rate_limit": "it reached its usage limit", "authentication_failed": "it isn't signed in",
          "billing_error": "there is a billing problem", "server_error": "the service had a problem",
          "account_on_hold": "the account is on hold", "oauth_org_not_allowed": "the organization denied access",
          "model_not_found": "the selected model is unavailable", "invalid_request": "the request was rejected",
          "cloud_credential_error": "the cloud credentials failed", "max_output_tokens": "it hit its output limit"}
# Set when Cipher itself was started from Claude Code. They would tie the agent to that session.
INHERITED = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_SOCKET",
             "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_CHILD_NOTES_DIR",
             "CLAUDE_CODE_LAUNCHED_BY_SESSION_IDS", "CLAUDE_PROJECT_DIR")


class ClaudeCode:
    name = "Claude"

    def launch(self, url: str, *, interactive=False) -> list[str]:
        program = shutil.which("claude.exe") or shutil.which("claude")
        if program is None:
            raise FileNotFoundError("claude")
        command = [program, "--settings", str(_settings_file(url))]
        return command if interactive else [*command, PROMPT]

    def environment(self, token: str) -> dict[str, str | None]:
        return {**dict.fromkeys(INHERITED), "CIPHER_TOKEN": token}

    def receive(self, agent, report: dict) -> dict:
        event, tool = report.get("hook_event_name"), report.get("tool_name", "")
        if event == "UserPromptSubmit":
            first = agent.state == "starting"
            agent.working()
            if first and agent.task:
                return {"hookSpecificOutput": {
                    "hookEventName": event, "additionalContext": TASK.format(task=agent.task)}}
        elif event == "PermissionRequest":
            agent.waiting(APPROVE.get(tool, "approve something"))
        elif event in ("PreToolUse", "PostToolUse"):
            agent.working(DOING.get(tool, "") if event == "PreToolUse" else "")
        elif event == "Stop":
            if report.get("background_tasks"):
                agent.working("waiting for something it started")  # it will carry on by itself
            else:
                agent.finished(report.get("last_assistant_message") or "")
        elif event == "StopFailure":
            reason = FAILED.get(report.get("error"))
            if not reason:
                # Classify locally. Never speak untrusted error text or add it to chat.
                message = str(report.get("last_assistant_message", ""))[:1500].casefold()
                if any(term in message for term in ("subscription", "billing", "payment is past due")):
                    reason = "there is a subscription or billing problem"
            agent.failed(reason or "the service reported an error")
        return {}


def settings_path() -> Path:
    return Path(tempfile.gettempdir()) / f"cipher-claude-{os.getpid()}.json"


def _settings_file(url: str) -> Path:
    """The token is not in it: Claude Code reads that from the environment."""
    hook = {"type": "http", "url": url, "timeout": 10,
            "headers": {"Authorization": "Bearer $CIPHER_TOKEN"}, "allowedEnvVars": ["CIPHER_TOKEN"]}
    path = settings_path()
    if not path.exists():
        atexit.register(path.unlink, missing_ok=True)
    path.write_text(json.dumps({"hooks": {event: [{"hooks": [hook]}] for event in EVENTS}}), encoding="utf-8")
    return path
