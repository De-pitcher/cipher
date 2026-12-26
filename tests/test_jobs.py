import queue
import threading
from threading import Event

import numpy as np
import pytest

from cipher import jobs
from cipher.app import Assistant
from cipher.voice import Speaker


@pytest.fixture(autouse=True)
def clean_jobs(monkeypatch):
    monkeypatch.setattr(jobs, "announcements", queue.Queue())
    monkeypatch.setattr(jobs, "_running", [])


class FakeSpeaker:
    def __init__(self):
        self.said, self.quiet, self.stops, self.on_say = [], True, 0, lambda: None

    def say(self, text):
        self.said.append(text)
        self.on_say()

    def stop(self):
        self.stops += 1

    def idle(self):
        return self.quiet


@pytest.fixture
def assistant():
    a = Assistant.__new__(Assistant)  # skip loading the models
    a.speaker, a._turn, a._listening = FakeSpeaker(), threading.Lock(), False
    a._cancel, a._keys = Event(), queue.Queue()
    return a


def test_finished_job_is_announced_and_forgotten():
    go = Event()
    job = jobs.start("test", "test job", lambda cancelled: go.wait(2) and "Done.")
    assert jobs.running("test") == [job] and jobs.running("other") == []
    go.set()
    assert jobs.announcements.get(timeout=2) == "Done."
    assert jobs.running("test") == [] and job.cancel() is False


def test_cancelled_job_stays_silent():
    ended = Event()

    def work(cancelled):
        cancelled.wait(2)
        ended.set()
        return "Done."

    job = jobs.start("test", "test job", work)
    assert job.cancel() is True and job.cancel() is False
    assert ended.wait(2) and jobs.running("test") == []
    with pytest.raises(queue.Empty):
        jobs.announcements.get(timeout=0.1)


def test_crashed_job_says_so():
    jobs.start("test", "backup", lambda cancelled: 1 / 0)
    assert jobs.announcements.get(timeout=2) == "The backup failed."


def test_announcement_waits_for_silence(assistant):
    assistant.speaker.quiet = False
    assert not assistant._announce("Done.")
    assistant.speaker.quiet = True
    assistant._interrupt_and_listen()
    assert not assistant._announce("Done.")
    assert assistant.speaker.said == []
    assistant._stop_listening()
    assert assistant._announce("Done.")
    assert assistant.speaker.said == ["Done."]


def test_announcement_backs_off_if_the_key_goes_down_as_it_starts(assistant):
    assistant.speaker.on_say = lambda: setattr(assistant, "_listening", True)
    assert not assistant._announce("Done.")
    assert assistant.speaker.stops == 1


def test_announcement_waits_for_the_current_request(assistant):
    announced = Event()
    with assistant._turn:
        threading.Thread(target=lambda: assistant._announce("Done.") and announced.set(), daemon=True).start()
        assert not announced.wait(0.1)
    assert announced.wait(2)


def test_speaker_is_idle_only_after_everything_has_played():
    finish = Event()
    speaker = Speaker(synth=lambda t: (np.zeros(1), 16000), player=lambda *_: finish.wait(2))
    assert speaker.idle()
    speaker.say("one")
    assert not speaker.idle()
    finish.set()
    speaker.wait()
    assert speaker.idle()


def test_llm_reads_the_finished_turn_after_speech_is_prepared(assistant):
    warmed, preparing = Event(), [True]

    class FakeBrain:
        def reply(self, text, cancel):
            yield "Done."

        def trim(self):
            pass

        def warm_up(self):
            assert not preparing[0]
            warmed.set()

    assistant.brain, assistant._turn_done = FakeBrain(), Event()
    assistant.speaker.preparing = lambda: preparing[0]
    threading.Thread(target=assistant._warm_loop, daemon=True).start()
    assistant.handle("hello", Event())
    assert not warmed.wait(0.15)
    preparing[0] = False
    assert warmed.wait(2)
