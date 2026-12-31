"""Fresh phrasing check, scored after the development and regression loops."""
from lab import save, source
from probe_workspace import ITEMS, needed, trial

QUESTIONS = {
    "languages": [
        "What is the predominant programming language over in {p}?",
        "What language accounts for most files in {p}?",
        "Tell me which languages are used in the project {p}.",
        "If I open {p}, which languages am I likely to see?",
        "Give me a rundown of the main languages in {p}.",
        "How does {p} break down by programming language?",
        "What's the code for {p} mostly written in?",
        "Which programming language comes out on top in {p}?",
    ],
    "sources": [
        "How many source files are we talking about in {p}?",
        "Give me an idea of how many code files {p} contains.",
        "Could you count the actual sources under {p}?",
        "Tell me the total for source code files within {p}.",
        "What is the source file count of {p} right now?",
        "Let's get a count of implementation files from {p}.",
        "How many files with code does {p} have?",
        "Show the total number of program files stored in {p}.",
    ],
    "changes": [
        "Tell me what's staged and unstaged on {p}.",
        "Is there uncommitted work sitting in {p}?",
        "Show a summary of the Git working tree for {p}.",
        "What's different in the {p} project compared with my last commit?",
        "Are any changes awaiting a commit under {p}?",
        "How much work is pending in the {p} checkout?",
        "Does Git show anything dirty for {p}?",
        "Anything new since I committed in {p}?",
    ],
    "activity": [
        "Bring me up to speed on the most recent commit in {p}.",
        "What was I doing the last time I worked in {p}?",
        "Which commit came last for {p}?",
        "Tell me about the newest work in {p}.",
        "What can you tell me about the latest check-in to {p}?",
        "What did we last finish in {p}?",
        "Please remind me of the last task I worked on in {p}.",
        "What's the message from the most recent Git commit in {p}?",
    ],
    "readiness": [
        "Can you check if {p} is ready for startup?",
        "What's blocking the launch of {p}?",
        "Before attempting to launch {p}, check its prerequisites.",
        "Is there any reason {p} might fail to start?",
        "Which startup requirements are missing for {p}?",
        "Would we be able to run {p} as things stand?",
        "Show the startup blockers for {p}.",
        "Do a preflight on {p} for me.",
    ],
    "startup": [
        "How does a developer launch {p}?",
        "I'd like the command to run {p} on my machine.",
        "What should I type to run {p} in development mode?",
        "Walk me through how to start {p} locally.",
        "What's the development startup command for {p}?",
        "Which script should I use to launch {p}?",
        "What steps would bring the {p} project up?",
        "Show me how I could run the app in {p}.",
    ],
}
NEGATIVES = [
    "How much memory does this service need to run?",
    "Will the startup script delete any files?",
    "Undo my uncommitted changes.",
    "Is there an online demo of this app?",
    "Give me a rough estimate of how many hours I worked last week.",
    "What are the release notes for the last three versions?",
    "Run the project on port 9000 instead.",
    "How do I run a benchmark in this project?",
    "Which source files contain a comment about billing?",
    "Do not tell me how to start this app.",
    "How many lines did the last commit remove?",
    "What is the most popular programming language in schools?",
]


def cases():
    for i, item in enumerate(ITEMS):
        for facet, templates in QUESTIONS.items():
            for template in templates:
                yield (
                    facet,
                    template.format(p=item.name),
                    [ITEMS[(i + 2) % len(ITEMS)]],
                    [item.name, *needed(facet, item)],
                )
    for words in NEGATIVES:
        yield "control", words, [], []


if __name__ == "__main__":
    report = trial(cases)
    report["machine"] = source()
    save("challenge_results.json", report)
    print(report["scores"])
