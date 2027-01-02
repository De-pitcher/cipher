# Live voice checks for conversation and workspace control

Start a fresh session from the Cipher repository with `uv run python main.py --timings`.
Use one press of Right Ctrl per numbered turn. Leave a manually opened PowerShell
window beside Cipher as a control. It should never appear in Cipher's count or close.

Use a trusted test project with no unsaved work. The Claude checks require Claude Code
and shell reuse enabled. For the last two groups replace “Atlas API” with an indexed
project whose development script you have reviewed and are willing to run. Use a
project with siblings if possible. If the target or operation differs from the
expected one, cancel and record the mismatch. Skip unavailable integrations and mark
them untested.

## 1. References and counts

1. “How many files are in the Cipher project?”
2. “How many of those are Python?”
3. “What is the GitHub origin username on this machine?”
4. “The repository owner.”
5. “What's my Git author in Cipher?”

Check that the subset uses the same project and cannot exceed the total. The count
includes existing tracked and non-ignored untracked files. In a clean checkout
without exclusions, compare with `git ls-files --cached --others --exclude-standard --deduplicate`
in your control window. Cipher should ask which identity you mean on turn 3. Compare
the owner with the repository page. An organization can own the repository. The
author is a separate Git setting. Keep account details out of public test reports.

## 2. Interrupting the wrong question

6. “Open a terminal.”
7. “How many terminals are open?”
8. “Start Claude in Cipher.”
9. “Close the terminal where Claude is in.”
10. “Hello.”

Turn 7 should answer the status question. Turn 9 should report no matching agent
terminal. No task should be read back or sent to Claude. The greeting should work.

## 3. One terminal, two processes

11. “Open Cipher in the terminal.”
12. “Initialize Claude in it.”
13. “Yes, without a task.”
14. “How many terminals have you opened?”
15. “Exit Claude from the current terminal.”
16. “Yes.”
17. “Which terminals are open?”

Before turn 13 check that the prompt specifies the existing terminal and no task.
Expect one terminal. Before turn 16 check that Cipher proposes preserving PowerShell.
Check the original prompt is usable again. A separate agent console or a trust
dialogue is a different case. Do not approve a close to simulate an exit.

## 4. Cancel and reject stale consent

18. “Close the terminal.”
19. “How many terminals are open?”
20. “Yes.”
21. “Close the terminal.”
22. “Yes.”

The status question should invalidate the first close. Turn 20 should leave the
shell running. Turn 22 should close only the confirmed Cipher-owned shell.

## 5. Select a project and inspect the command

23. “Open Atlas API and start the server.”
24. “Cancel.”
25. “Open Atlas API in the terminal.”

Check the proposed project, command and window against the manifest. Resolve any
ambiguity before continuing. Cancellation must leave zero new windows or processes.
Turn 25 should open only PowerShell. If the project uses an unsupported package
manager, expect a refusal. Do not count that as a completed server test.

## 6. Supervise the server

26. “Run the server in the most recent terminal.”
27. “Yes.”
28. “Is the server running?”
29. “Stop the server.”
30. “Yes.”

Wait for the startup report before turn 28. Compare the port with the server's own
output and check the application separately. A listening port alone cannot establish
application health. Confirm the server process exits, PowerShell stays usable and
the independent control window survives.

## What to record

For each miss, capture the turn number, intended wording, actual transcript, spoken
reply, observed state, transcription time, route and first reply time. Keep the
first cold request separate from repeated requests. Repeat any miss once by typing
the intended words in a fresh `uv run python main.py --text --mute --timings`
session with the same setup.
Text mode still runs actions. An incorrect transcript with a correct typed result
points to recognition. Correct text with an incorrect proposal points to routing.
A correct proposal followed by incorrect state points to execution.

Stop on any unapproved operation, incorrect target, unintended assignment or false
success report. Repeat affected sequences with your own wording after fixes. These
30 turns are a smoke test. The [wider evaluation](DESIGN.md) also calls for unseen
dialogues and representative speech samples.
