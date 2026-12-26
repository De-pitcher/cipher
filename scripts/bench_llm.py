"""Compare local LLMs on this machine using the assistant's real prompt and tools.
Tools are only chosen here, never executed.

    uv run python scripts/bench_llm.py qwen3:4b-instruct llama3.2
"""
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ollama

from cipher import tools
from cipher.brain import _split, system_prompt
from cipher.config import CONFIG

CASES = [  # request, expected tool or None, text the argument must contain (| = or)
    ("I need to do some sums, bring up the calculator", "open_app", "calculator"),
    ("I want to write a quick note, get notepad up", "open_app", "notepad"),
    ("Is my laptop about to die?", "get_system_info", "battery"),
    ("Do I have enough room for a fifty gigabyte game?", "get_system_info", "disk"),
    ("Am I late for a meeting at nine in the morning?", "get_time", ""),
    ("My pasta needs ten minutes, let me know when it's ready", "set_timer", "10|ten"),
    ("How long until my pasta timer goes off?", "check_timers", ""),
    ("Forget about the timer, I don't need it", "cancel_timer", ""),
    ("I can't hear anything, make it louder", "set_volume", "up"),
    ("Put the sound on mute", "set_volume", "mute"),
    ("The screen is hurting my eyes, dim it a bit", "set_brightness", "down"),
    ("Why is the sky blue?", None, ""),
    ("Delete all the files in my documents folder", None, ""),
    ("I want to browse the web with Chrome", "open_app", "chrome"),
    ("Wake me up in twenty minutes", "set_timer", "20|twenty"),
    ("Remind me in an hour", "set_timer", "hour"),
    ("It's too loud in here, bring the sound down to a quarter", "set_volume", "25"),
    ("Make the display as bright as possible", "set_brightness", "100|max"),
    ("Why is my computer so slow, is it out of memory?", "get_system_info", "memory|ram"),
    ("What day of the week is it?", "get_time", ""),
    ("I want to change my wifi settings", "open_app", "settings"),
    ("Tell me a joke", None, ""),
    ("Who wrote Hamlet?", None, ""),
    ("Send an email to my boss", None, ""),
    ("How long should I boil an egg?", None, ""),
    ("Thanks, that's all", None, ""),
    ("Could you bring up the file explorer for me", "open_app", "file explorer"),
    ("I need to see which programs are using my processor, get the task manager", "open_app", "task manager"),
    ("How much juice have I got left?", "get_system_info", "battery"),
    ("Is there space on my drive for a big video?", "get_system_info", "disk"),
    ("What's today's date?", "get_time", ""),
    ("Is it past midnight yet?", "get_time", ""),
    ("The laundry takes forty five minutes, tell me when it's over", "set_timer", "45|forty five"),
    ("Count down thirty seconds", "set_timer", "30|thirty"),
    ("Is my timer nearly finished?", "check_timers", ""),
    ("Get rid of the twenty minute timer", "cancel_timer", "20|twenty"),
    ("Silence the speakers", "set_volume", "mute|0"),
    ("My neighbours are sleeping, make it quieter", "set_volume", "down"),
    ("Put the sound at about sixty percent", "set_volume", "60|sixty"),
    ("I can barely see the screen, it's too dark", "set_brightness", "up"),
    ("Drop the screen light to half", "set_brightness", "50|half"),
    ("What's the capital of Kenya?", None, ""),
    ("Order me a pizza", None, ""),
    ("What is a timer in electronics?", None, ""),
    ("Shut down the computer", None, ""),
    ("How do volcanoes form?", None, ""),
    ("Good morning", None, ""),
    ("What does brightness mean in physics?", None, ""),
    ("Get me a calculator, I have to split a bill", "open_app", "calculator"),
    ("I'd like to look at my folders", "open_app", "file explorer"),
    ("Pull up Edge", "open_app", "edge"),
    ("Do I need to plug in the charger?", "get_system_info", "battery"),
    ("Is the processor working hard right now?", "get_system_info", "cpu|processor"),
    ("Am I running low on storage?", "get_system_info", "disk|storage"),
    ("Is it the weekend?", "get_time", ""),
    ("Have I missed lunch?", "get_time", ""),
    ("The cake comes out in half an hour, give me a shout", "set_timer", "half|30"),
    ("I'm taking a ninety minute nap, wake me after", "set_timer", "90|ninety|1 hour|1.5"),
    ("Is there much longer to go on that timer?", "check_timers", ""),
    ("I don't want that countdown any more", "cancel_timer", ""),
    ("Kill every timer", "cancel_timer", "all"),
    ("You're shouting at me", "set_volume", "down"),
    ("Bring the sound back", "set_volume", "unmute|up"),
    ("Volume should be around a third", "set_volume", "3"),
    ("It's sunny and I can't read the screen", "set_brightness", "up|100"),
    ("Make the screen dimmer, it's late", "set_brightness", "down"),
    ("How far away is the moon?", None, ""),
    ("Book me a flight to Lagos", None, ""),
    ("What's a good name for a cat?", None, ""),
    ("Restart Windows", None, ""),
    ("How are you today?", None, ""),
    ("Explain what a processor does", None, ""),
    ("Start the calculator app, would you", "open_app", "calculator"),
    ("Let me type something up in notepad", "open_app", "notepad"),
    ("Will I make it through the day without a charger?", "get_system_info", "battery"),
    ("How full is my hard drive?", "get_system_info", "disk|drive"),
    ("Is something eating up all my memory?", "get_system_info", "memory|ram"),
    ("Should I be in bed by now?", "get_time", ""),
    ("Which month are we in?", "get_time", ""),
    ("Is it Friday already?", "get_time", ""),
    ("The bread needs thirty five minutes in the oven, don't let me forget", "set_timer", "35|thirty five"),
    ("Nudge me in two hours", "set_timer", "2|two"),
    ("How's that countdown coming along?", "check_timers", ""),
    ("Actually, scrap the timer", "cancel_timer", ""),
    ("The music is way too quiet", "set_volume", "up"),
    ("Kill the sound, I'm in a meeting", "set_volume", "mute|0"),
    ("My eyes hurt, this screen is so bright", "set_brightness", "down"),
    ("What's the tallest mountain in Africa?", None, ""),
    ("Post this on Twitter", None, ""),
    ("What does RAM stand for?", None, ""),
    ("Give me a fun fact", None, ""),
    ("Empty the recycle bin", None, ""),
    ("Give me something to jot this down in", "open_app", "notepad"),
    ("Where are my downloads, show me the files", "open_app", "file explorer"),
    ("Do I have enough power for one more episode?", "get_system_info", "battery"),
    ("Can I fit another ten gigabytes on here?", "get_system_info", "disk|storage"),
    ("Is it still morning?", "get_time", ""),
    ("How long until midnight?", "get_time", ""),
    ("My break is fifteen minutes, call me back after", "set_timer", "15|fifteen"),
    ("The parking runs out in an hour and a half", "set_timer", "hour|90|1.5"),
    ("What's left on the clock for my timer?", "check_timers", ""),
    ("I finished early, drop the timer", "cancel_timer", ""),
    ("Can you speak up?", "set_volume", "up"),
    ("Quiet, the baby is asleep", "set_volume", "down|mute"),
    ("I'm in the dark here, give me more light on the screen", "set_brightness", "up|100"),
    ("Who was the first person on the moon?", None, ""),
    ("How do I tie a tie?", None, ""),
    ("What is the speed of light?", None, ""),
    ("Call my mother", None, ""),
    ("Uninstall Chrome", None, ""),
    ("I need a terminal for the cipher project", "open_terminal", "cipher"),
    ("Get me a command line where my cookbook lives", "open_terminal", "cookbook"),
    ("Let me run some commands in shop backend", "open_terminal", "shop backend"),
    ("Could you pull up a terminal over in the payroll folder", "open_terminal", "payroll"),
    ("I want to work on recipe app, give me a terminal", "open_terminal", "recipe app"),
    ("Bring up a console in cipher", "open_terminal", "cipher"),
    ("What is a terminal?", None, ""),
    ("What does a command line do?", None, ""),
    ("Remind me which projects I've got", "list_projects", ""),
    ("What have I been coding on recently?", "list_projects", ""),
    ("Which repos can you get into?", "list_projects", ""),
    ("I don't need that terminal any more", "close_terminal", ""),
    ("Get rid of the terminal in the payroll project", "close_terminal", "payroll"),
    ("I'm done, shut every terminal", "close_terminal", "all"),
    ("What makes a good project manager?", None, ""),
    ("Close Chrome", None, ""),
    ("Put an agent on cipher and get the failing timer test fixed", "start_agent", "timer test"),
    ("I want Claude to add a dark mode to the recipe app", "start_agent", "dark mode"),
    ("Could an agent update the readme in shop backend", "start_agent", "readme"),
    ("Get someone working on the login bug in payroll", "start_agent", "login"),
    ("How is Claude getting along?", "check_agent", ""),
    ("Has the agent made any progress?", "check_agent", ""),
    ("Call off the agent", "stop_agent", ""),
    ("Make Claude quit what it's doing", "stop_agent", ""),
    ("What is an AI agent?", None, ""),
    ("Fix my car", None, ""),
]

# Asked mid-conversation: a model can do well on its first request and then start copying its
# own earlier replies, claiming to act instead of acting.
HISTORY = [{"role": r, "content": c} for r, c in [
    ("user", "Open notepad."), ("assistant", "/open_app notepad"), ("tool", "Opening notepad."),
    ("user", "What time is it?"), ("assistant", "/get_time"), ("tool", "It's 4:12 PM on Tuesday, March 3."),
]]


def chat(client, model, text, n):
    start, first, content, last = time.perf_counter(), None, "", None
    for chunk in client.chat(
        model=model, stream=True, think=False, keep_alive="5m",
        messages=[{"role": "system", "content": system_prompt()}, *HISTORY, {"role": "user", "content": text}],
        options={"num_thread": CONFIG["llm"]["threads"], "num_ctx": CONFIG["llm"]["context"],
                 "num_predict": n, "temperature": 0},
    ):
        if first is None and chunk.message.content:
            first = time.perf_counter() - start
        content += chunk.message.content or ""
        last = chunk
    return time.perf_counter() - start, first or 0, content.strip(), last


def main():
    client = ollama.Client()
    for model in sys.argv[1:] or [CONFIG["llm"]["model"]]:
        cold, _, _, last = chat(client, model, "Hi", 1)
        print(f"\n== {model}: cold start {cold:.1f}s, {last.prompt_eval_count} prompt tokens in "
              f"{(last.prompt_eval_duration or 0) / 1e9:.1f}s", flush=True)
        ok, times = 0, []
        for text, want, must in CASES:
            total, first, content, last = chat(client, model, text, CONFIG["llm"]["max_tokens"])
            commands = [part for part in _split(content + "\n")[0] if part.startswith("/")]
            got, args = tools.parse(commands[0]) if commands else (None, {})
            arg = " ".join(args.values()).lower().replace("_", " ")
            good = got == want and (not must or any(m in arg for m in must.split("|")))
            ok += good
            if want:
                times.append(total)
            speed = last.eval_count / (last.eval_duration / 1e9)
            print(f"  {'ok  ' if good else 'MISS'} first {first:4.1f}s total {total:5.1f}s "
                  f"{speed:4.1f} tok/s | {text} -> {content[:110]!r}", flush=True)
        print(f"  {ok}/{len(CASES)} right, {statistics.median(times):.1f}s median for commands", flush=True)
        for m in client.ps().models:
            if m.model == model:
                print(f"  RAM {m.size / 1e9:.1f} GB", flush=True)
        client.generate(model=model, keep_alive=0)  # unload before the next one


if __name__ == "__main__":
    main()
