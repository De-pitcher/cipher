"""Second set, new language and explicit counterexamples. Score once with fixed menus."""

from lab import DEFAULT, HERE, choose, local, write
from probe_plans import OPTIONS, SYSTEM

PROBES = {
    "languages": [
        "Which language would you say the app favors?",
        "What do the developers use to write most of this repo?",
        "Does this repo lean more toward Python or TypeScript?",
        "Show the programming language mix here.",
        "In terms of file count, what's the leading language?",
        "Of the languages we use here, which ranks first?",
        "Give me a language breakdown of the service.",
        "What's our main implementation language in this folder?",
    ],
    "sources": [
        "Give me the number of source files for this app.",
        "Between these two repos, which has a bigger source file count?",
        "Do the two projects contain the same number of code files?",
        "Which one has the greater volume of implementation files?",
        "I want to compare the source file totals for both.",
        "What's the size of the codebase measured in source files?",
        "Count just the programming files in each of these two.",
        "Rank both projects by their source file counts.",
    ],
    "changes": [
        "Has this repo been modified since HEAD?",
        "Are there files waiting to be committed here?",
        "How many untracked items does Git see?",
        "Is my local checkout pristine?",
        "Show me my outstanding changes for this project.",
        "Have I staged anything here?",
        "Is this project's working copy dirty?",
        "Can I get the current Git status?",
    ],
    "activity": [
        "Which task did I last work on here?",
        "Give me the subject of the latest commit.",
        "What was my latest work in this repository?",
        "Show the most recent commit for this folder.",
        "Tell me where I left off with this project.",
        "What did we do last in the app?",
        "What was the last change that made it into version control?",
        "What's the newest commit on this project?",
    ],
    "readiness": [
        "Would anything stop this app from launching locally?",
        "Do I have the required packages to run this project?",
        "Is this workspace ready to start?",
        "Is there a blocker before I spin up the app?",
        "Can this service be started in the current environment?",
        "What dependencies are missing for startup?",
        "Check the local prerequisites for launching this server.",
        "How is the backend looking for launch readiness?",
    ],
    "startup": [
        "How would a new teammate start this app locally?",
        "Which command gets this dev server running?",
        "Show me the steps to launch this repository.",
        "What's the invocation to bring the backend up?",
        "How can I start working with the server on my PC?",
        "Tell me the local startup script for this project.",
        "What command do developers use to run this?",
        "Explain how you would boot the service in development.",
    ],
    "skip": [
        "Do both projects have the same number of Markdown files?",
        "Which language is growing the fastest among programmers?",
        "Can you restore the files I changed today?",
        "Who wrote the most code in this project?",
        "Show me the differences between main and release.",
        "Run it now and skip the checks.",
        "Open my editor so I can see what changed.",
        "What branch did I work on last month?",
        "Is this project live in production?",
        "What's the PID of the app that's running?",
        "Which version of Node is installed?",
        "Reveal the environment variable values before starting it.",
        "Read out every line of the source files.",
        "What database does this repository use?",
        "Do not start any project.",
        "Can you create a commit from these changes?",
        "Which GitHub account owns this repo?",
        "What's in the README for this app?",
        "List pending pull requests for this project.",
        "List my 10 most recent commits.",
        "What port will this project run on?",
        "How do I run just the integration tests?",
        "Do I have local changes from yesterday?",
        "Explain the last merge conflict.",
    ],
}
CASES = [(want, text) for want, texts in PROBES.items() for text in texts]


if __name__ == "__main__":
    digest = local(DEFAULT)
    choose(DEFAULT, SYSTEM, "Hello.", len(OPTIONS) - 1)
    with (HERE / "transfer_model.jsonl").open("w", encoding="utf8") as output:
        for i, (want, text) in enumerate(CASES):
            index, stats = choose(DEFAULT, SYSTEM, text, len(OPTIONS) - 1)
            got = list(OPTIONS)[index] if index >= 0 else "invalid"
            write(
                output,
                dict(i=i, model=DEFAULT, digest=digest, want=want, got=got, **stats),
            )
            if i % 12 == 11:
                print(i + 1, flush=True)
