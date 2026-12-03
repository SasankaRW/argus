"""Was that for Ari? A follow-up heard without "Hey Ari" is checked first: the TV, a video or a call gets no answer
and leaves no trace in the chat; talking to Ari is answered as before."""

from __future__ import annotations

from types import SimpleNamespace

from argus.worker import Worker
from argus.worker import think as think_mod
from fakes import FakeOllama
from test_ari_think import make, settle
from test_worker import Server, client, wait_for

FIRST = "what do you make of my week so far"
# what the listener sends with a follow-up heard without "Hey Ari" (voice_live: the language check's keys)
HEARD_WITHOUT_WAKE = {"accepted": 0.71, "top": "en", "top_p": 0.93, "follow_up": True, "no_wake": True}
SAID = "Pretty busy! Want me to sort your downloads?"


def chat_then_follow_up(tmp_path, judged: dict, heard: str, answer: str = "Sure thing.",
                        spoken: bool = False) -> tuple[dict, list]:
    replies = {"qwen2.5-coder:7b": [{"reply": SAID}, judged, {"reply": answer}]}
    with FakeOllama(replies) as ol, Server(make(tmp_path).open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop", "session"], ollama_url=ol.url, watch_folders=False)
        w.register()
        conv = cl.post("/ari", {"text": FIRST, "source": "voice"})["conv"]
        settle(cl, w, conv)
        r = cl.post("/ari", {"text": heard, "conv": conv, "source": "voice",
                             "heard": HEARD_WITHOUT_WAKE})
        for _ in range(6):
            w.run_once(wait=1)
            if wait_for(lambda: cl.get(f"/jobs/{r['job_id']}")["state"] in ("succeeded", "dead"), timeout=5):
                break
        if spoken:  # the listener reports every answer, an unspoken one too: the turn stays hidden
            cl.get(f"/ari/{conv}")
            cl.post("/ari/spoken", {"conv": conv, "answer_ms": 900, "spoken": False, "empty": True})
        return cl.get(f"/ari/{conv}"), ol.requests


def test_the_tv_after_an_answer_gets_no_reply_and_leaves_no_trace(tmp_path):
    heard = "Good dig their app up Appreciate it Zoom Ollama and the rest of the gang in Paris"
    got, sent = chat_then_follow_up(tmp_path, {"for_me": False, "why": "unrelated phrases"}, heard)
    texts = [t["text"] for t in got["turns"]]
    assert texts == [FIRST, SAID]  # neither the TV's words nor an empty answer
    assert got["ignored"]  # the listener knows to say nothing
    judge = next(m for m in sent if "said TO Ari" in str(m))
    assert SAID in str(judge) and "0.71" in str(judge)  # it saw what Ari said, and how sure the recogniser was


def test_talking_to_ari_is_answered_as_before(tmp_path):
    heard = "honestly it was a pretty slow one with lots of long meetings"
    got, _ = chat_then_follow_up(tmp_path, {"for_me": True, "why": "answers Ari"}, heard, "Okay, later then.")
    assert [t["text"] for t in got["turns"]] == [FIRST, SAID, heard, "Okay, later then."]
    assert "ignored" not in got


def test_typed_messages_and_wake_phrase_requests_are_never_checked(tmp_path):
    replies = {"qwen2.5-coder:7b": [{"reply": SAID}, {"reply": "Fine."}]}
    with FakeOllama(replies) as ol, Server(make(tmp_path).open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "pc", capabilities=["desktop", "session"], ollama_url=ol.url, watch_folders=False)
        w.register()
        conv = cl.post("/ari", {"text": FIRST})["conv"]
        settle(cl, w, conv)
        cl.post("/ari", {"text": "a jumble of words about Paris and Zoom app ideas", "conv": conv, "source": "voice",
                         "heard": {"accepted": 0.9, "follow_up": True}})  # "Hey Ari" in a conversation: no no_wake
        settle(cl, w, conv)
        assert not any("said TO Ari" in str(m) for m in ol.requests)


def fake_ctx(history: list[dict], answer: dict | None = None) -> SimpleNamespace:
    calls: list = []

    def llm(*a, **k):
        calls.append(a)
        return SimpleNamespace(**answer)

    ctx = SimpleNamespace(input={"history": history}, local_tiers=lambda: ["T1"], llm=llm,
                          last_answer=SimpleNamespace(tier="T1"), step=lambda name, fn: fn(), calls=calls)
    return ctx


def test_video_lines_are_dropped_without_asking_a_model():
    ctx = fake_ctx([{"role": "ari", "text": SAID}])
    assert think_mod.for_me(ctx, "and thank you so much for watching, see you in the next one")[0] is False
    assert think_mod.for_me(ctx, "don't forget to like and subscribe")[0] is False
    assert ctx.calls == []


def test_short_follow_ups_and_ari_by_name_skip_the_check():
    ctx = fake_ctx([{"role": "ari", "text": SAID}])
    for said in ("yes please", "the second one", "Ari what about tomorrow then", "okay so Ari can you do it at five"):
        assert think_mod.for_me(ctx, said)[0] is True
    assert ctx.calls == []


def test_a_model_that_fails_means_answer_as_before():
    ctx = fake_ctx([{"role": "ari", "text": SAID}])

    def broken(*a, **k):
        raise RuntimeError("model down")

    ctx.llm = broken
    assert think_mod.for_me(ctx, "so the plan for the quarter is mostly about the new office move")[0] is True


def test_the_for_me_eval_scores_and_counts_both_mistakes():
    from argus.ari import ari_eval
    from argus.ari.ari_for_me_cases import CASES

    def always_for_ari(task: dict) -> dict:
        return {"why": "sure", "for_me": True}

    out = ari_eval.run_for_me(CASES, always_for_ari, log=lambda *_: None)
    assert out["of"] == len(CASES) and out["you_ignored"] == 0
    # only the model's verdicts count against it: the video lines are dropped before any model is asked
    assert out["tv_answered"] == sum(1 for _s, h, want in CASES if not want and not think_mod.MEDIA_TALK.search(h))


def test_the_listener_s_report_afterwards_does_not_bring_the_tv_back(tmp_path):
    heard = "Good dig their app up Appreciate it Zoom Ollama and the rest of the gang in Paris"
    got, _ = chat_then_follow_up(tmp_path, {"why": "a jumble", "for_me": False}, heard, spoken=True)
    assert [t["text"] for t in got["turns"]] == [FIRST, SAID] and got["ignored"]
