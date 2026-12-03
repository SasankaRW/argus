"""The listener marks a follow-up heard without "Hey Ari" (`no_wake`), so argusd can check it was said to Ari; words
after "Hey Ari" in the same conversation, or after the Talk button, are never marked."""

from __future__ import annotations

from test_ari_one_turn import Scene
from test_worker import wait_for


class Noting(Scene):
    """A Scene that keeps how each question was heard (what the listener sends with it)."""

    def __init__(self, replies: dict[str, str]):
        super().__init__(replies)
        self.how: list[dict] = []
        for g in self.gates.values():
            g.set()

    def ask(self, q, partial=None):
        self.how.append(dict(self.talk.last_heard))
        return super().ask(q, partial)


def test_a_follow_up_without_the_wake_phrase_is_marked():
    s = Noting({"what is the plan": "Gym at six.", "and after that": "Work."})
    s.say("Hey Ari, what is the plan", at=0.0)
    s.at(1.3)
    wait_for(lambda: s.player.said == ["Gym at six."])
    s.say("and after that", at=4.0)
    s.at(5.5)
    wait_for(lambda: len(s.asked) == 2)
    s.finish()
    assert not s.how[0].get("no_wake")  # woken with "Hey Ari"
    assert s.how[1].get("no_wake") and s.how[1].get("follow_up")


def test_hey_ari_inside_a_conversation_is_not_marked():
    s = Noting({"what is the plan": "Gym at six.", "and after that": "Work."})
    s.say("Hey Ari, what is the plan", at=0.0)
    s.at(1.3)
    wait_for(lambda: s.player.said == ["Gym at six."])
    s.say("Hey Ari, and after that", at=4.0)
    s.at(5.5)
    wait_for(lambda: len(s.asked) == 2)
    s.finish()
    assert s.how[1].get("follow_up") and not s.how[1].get("no_wake")


def test_after_the_talk_button_the_next_words_are_not_marked():
    s = Noting({"what is the plan": "Gym at six.", "and after that": "Work."})
    s.say("Hey Ari, what is the plan", at=0.0)
    s.at(1.3)
    wait_for(lambda: s.player.said == ["Gym at six."])
    s.talk.wake()  # the island's Talk button
    s.say("and after that", at=4.0)
    s.at(5.5)
    wait_for(lambda: len(s.asked) == 2)
    s.finish()
    assert not s.how[1].get("no_wake")
