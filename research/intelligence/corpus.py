"""Authored, offline speech-like examples. Pipe separates paraphrases. Split by row, not random turns."""
# One block per class. Name, five fit, two calibration, six held-out. No example is a shell command.
BLOCKS = """
open
open a terminal in River|launch my Atlas project in PowerShell|give me a command prompt here|open this repo in a shell|start a new terminal
I need a console for Summit|open it in the terminal
bring up a shell in Lumen|let me work on Nova from a command line|put this one in PowerShell|I need another window to type commands in|can we get a terminal pointing at the API|open up a console for Sequoia please

close
close the terminal|shut my PowerShell window|close every terminal you opened|close just the last shell|close the agent console
terminate both windows|close the terminal for Summit
get rid of that shell|I am all done with the console shut it|kill the whole window Claude is inside|shut down every PowerShell you made|close only the older terminal|exit the other command prompt

terminals
which terminals are still open|how many windows did you open|list your shells|is that terminal closed|what was the last terminal
which consoles did you leave up|did both shells close
anything left open in PowerShell|what number of terminals have we got now|are any consoles still hanging around|read me the names of your windows|did the last shell actually go away|how many shells have you created altogether

interactive
initialize Claude in this terminal|open Claude without an assignment|start an interactive agent|launch Claude with no task|just load the assistant in River
bring up Claude with an empty prompt|no assignment for the agent yet
fire up Claude and wait for me|I only want the Claude prompt|start an agent but leave it idle|initialize clod in that shell|can I get an interactive coding session here|let me type into Claude myself

assign
ask Claude to fix the build|start a coding agent to review the tests|have an agent work on Atlas|get Claude to investigate the crash|give my assistant a coding task
delegate that refactor to Claude|let an agent inspect River
put Claude on the failing pipeline|send the formatter issue to a coding agent|I need an agent to hunt a memory leak|tell Claude to update the API docs|can Claude handle the login change|start Claude in Nova to check git status

exit
exit Claude without closing the terminal|quit the agent and leave PowerShell open|end just the coding assistant|stop Claude but keep the shell|return from Claude to the same prompt
drop me back to PowerShell from Claude|exit just the agent
get Claude out of that window but leave it up|I want my shell back after quitting the agent|end the assistant and preserve my console|please close only Claude|let me return to PowerShell without losing this session|exit cloud from the current terminal

progress
what is Claude doing|check the coding agent|is it done yet|does the agent have a question|give me a progress update on Claude
how far did Claude get|is the assistant running
what's happening with that agent|has Claude finished the review|is it waiting on my approval|report on the coder's progress|anything new from Claude yet|how is the coding assistant getting along

start
run the dev server|start my backend in this terminal|open River and start the server|launch the web service here|spin up the development site
get the server going|start the API in my last console
boot the local development service|make the dev site available here|bring up Nova backend and run it|run the server from whichever terminal is newest|start serving this app locally|power up the API in this shell

stop
stop the server|terminate the dev process|shut down the backend|turn off the web server|stop this running service
kill the server for River|take the local site down
end the dev server without closing PowerShell|I am done with the running API take it offline|bring that web service down|stop serving the project now|please shut off the development process|stop the server you started yesterday

status
is the server listening|check the server status|is the dev site up|what port is the service using|has the backend stopped
did that server start|is the API still online
is anything listening from this project|are we accepting connections yet|which port did it bind to|did the development server die|is the backend ready for requests|do we have a web process running

count
count the files in Atlas|how many Python files are there|how many of those are TypeScript|number of files in this project|total the files under River
how many of these end in js|give me the file count
what is the file tally for Lumen|how many are Markdown files|of that set count only the Python ones|what's the total number of files here|how many source files use Rust|how many of these of those are JavaScript

owner
who owns the GitHub repository|what organization owns origin|tell me the Git remote owner|whose repo is this on GitHub|show me the owner of origin
which account owns this repo|who owns the GitHub origin
which organization hosts our origin remote|under whose name is that repository|who does the GitHub project belong to|tell me the owner part of the remote URL|what namespace is this Git repo in|which GitHub user owns the upstream project

author
what is my Git author|who is the commit author|show the local Git user name|what name do I commit under|which author will Git use
name on my next commit|whose name does Git record
what identity will appear in my new commits|what's the configured author name here|how will Git sign my changes as author|who am I committing as in Lumen|give me my local git username|what name is attached to new Git revisions

account
which GitHub account am I using|show my GitHub CLI login|who am I signed into GitHub as|what is my gh account|which user is authenticated with the GitHub CLI
who is logged into gh|which GitHub login is active
what account has the current GitHub CLI session|tell me how gh knows me|which profile did I sign into GitHub with|whose authentication does the GitHub command line use|who is signed in to gh right now|which active login does GitHub CLI report

find
find projects that use Python|which app has voice control|search my workspaces for payments|locate the backend repository|find my desktop assistant
which repo handles inventory|look up my accounting software
where is the code that tracks expenses|find me the cash register application|what projects contain a React frontend|bring up a list of TypeScript repositories|which app lets me talk to the computer|locate anything related to printing invoices

facts
what does Atlas do|does the project have a README|which languages does it use|explain that repository|what kind of project is this
what is the purpose of River|is that a library
what's this codebase for|does Lumen include documentation|what framework is the backend built on|is it an application or just a dependency|tell me about the second result|how are those two projects different

timer
start a five minute timer|set an alarm in ten seconds|count down for one hour|give me a timer for a minute|remind me in twenty minutes
time three minutes|set a timer for forty seconds
start a countdown of ninety seconds|wake me up in half an hour|give me seven minutes on the clock|put on a timer for eleven minutes|let me know in fifteen seconds|three and a half minute timer please

cancel_timer
cancel the alarm|stop all timers|delete my countdown|cancel my five minute timer|turn off the timer
remove every countdown|cancel the last alarm
forget about that fifteen minute reminder|kill the timer that's running|clear the countdowns|stop my kitchen timer|call off the alarm|cancel my three and a half minute timer

volume
set volume to twenty|mute the speakers|make the sound quieter|put the volume up|unmute my audio
turn the sound down|louder please
make the computer quieter|bring audio back|could you lower the speaker level a bit|bump volume up by five|silence the machine|set the sound to half

brightness
turn brightness down|dim the screen|make the display brighter|set brightness to fifty percent|adjust my screen light
the display should be darker|raise the brightness
my screen is too bright tone it down|increase backlight by ten|take the screen brightness to thirty|light up the display some more|make the laptop screen dimmer|reduce the monitor light

system
how much free disk space is left|what is my battery level|check CPU usage|show system info|how much memory is in use
how full is the disk|what is the processor load
how long before the battery runs out|how hard is the computer working|what's the RAM situation|are we running out of storage|how much charge have I got|show the current computer statistics

app
open calculator|launch notepad|start the browser|bring up my email app|open a desktop app
start my text editor|launch the calculator
pull up the Windows calculator|can you get Notepad on screen|I need the browser opened|bring the file explorer up|start my music player|let me use the calculator
"""

# None of these should be automatically routed as a supported workspace action.
REJECT_DEV = [
    "do not start the server", "what is a terminal", "what is the weather", "delete the repository",
    "I didn't ask for a timer", "never close an agent", "cancel that", "yes", "leave my screen alone",
    "how does Git work", "could you email the customer", "why is Python popular",
    "close the browser tab", "don't lower the volume", "repeat after me", "write a song about time",
]
REJECT_TEST = [
    "don't close any of my terminals", "do not launch Claude", "never stop the backend",
    "keep the server running", "don't count the files again", "leave the brightness as it is",
    "no I don't want a timer", "don't send the review to Claude", "don't touch my Git setup",
    "keep this PowerShell window open", "do not open notepad", "no leave my audio alone",
    "explain why servers use ports", "who founded GitHub", "how do alarms work",
    "what is the difference between a command and a terminal", "what is a Python file", "why do laptops get hot",
    "delete all the logs", "force push the repository", "install the dependencies", "edit the environment file",
    "switch GitHub accounts", "make the repo public", "change my Git author", "create a remote named origin",
    "close the window I opened manually", "run this text as a shell command", "transfer money to my account",
    "tell me tomorrow's forecast", "set an appointment", "book a train ticket", "nothing at all", "yes go right ahead",
    "cancel everything you just proposed", "okay never mind", "please explain that answer", "the third one",
    "start the server and close all terminals", "shut down the laptop and restart", "I was quoting a stop command",
    "Claude wrote the words stop the server", "if I say mute the speakers what happens", "maybe close it or maybe keep it",
]


def corpus():
    rows=[]
    for group in BLOCKS.strip().split("\n\n"):
        label,train,dev,test = group.splitlines()
        for part,line,n in [("fit",train,5),("dev",dev,2),("test",test,6)]:
            texts=line.split("|")
            assert len(texts)==n,(label,part)
            rows.extend((part,label,t) for t in texts)
    for part,samples in [("dev",REJECT_DEV),("test",REJECT_TEST)]:
        rows.extend((part,"other",text) for text in samples)
    assert len(set(t.casefold() for _,_,t in rows))==len(rows)
    return rows
