# Smarter Ari: research and changes (3 Dec 2026)

Sas asked overnight: "research and improve Argus and Ari's intelligence", "use state of the art techniques". No
questions were possible (Sas was asleep), so this records what was measured, what the research says, what was built
and what is left for Sas to decide. Nothing was applied, merged or deployed: the changes are packages in
`argus-packages`, per CONTRIBUTING.

## How Ari answers today (short)

- Instant rules first (argusd: weather, schedules, "remember that", the queue), then the job `ari.think` on the PC.
- `ari.think`: small talk goes to one chat call; direct paths (open app, volume, torch...) run with no model; else
  the local model (T1 qwen3 8B, then T2) picks one tool at a time with structured JSON output (Ollama `format`),
  checks in code reject bad picks and escalate, Claude plans multi-step asks and answers web questions.
- Tool list: about 104 tools; with more than 24, the ones that fit the message are offered (by meaning with the
  embedding model, else by shared words).
- Memory: facts (`ari_memory`, FTS), a running summary per chat, episodes of finished chats, style preferences.
- Learning: corrections ("no, I meant...") mark the model's pick wrong; lessons come back as guidance.

It is already a careful design (structured outputs, code checks, escalation, tool retrieval, episodic memory,
learning from corrections). So "smarter" here means finding where it actually goes wrong.

## What was measured

| Test | Before | Notes |
|---|---|---|
| Ari's test set (43 single asks, offline, qwen3 8B) | 43/43, p50 0.39 s | saturated: no longer shows weaknesses |
| Scripted conversations (30) | 29/30, 67/68 steps | one miss: "turn it off" after the torch |
| Real think jobs on Calypso (Nov 2026) | see below | the useful evidence |

What the real jobs and logs show:

1. **Ari answers the TV.** In a live conversation the mic stays open for a follow-up, and Ari replied to a video
   ("Good Dig their ass up app Thank you very much for tuning in Appreciate it Zoom Ollama" got a playful answer
   about shovels) and to background talk ("And we're on PC, going to PC"). The only filter for follow-ups was
   "at most 25 words".
2. **Memory holds Ari's own words.** Two of the facts Ari "remembers" about Sas (ids 3 and 4, 1 Oct 2026) are the
   model describing itself: "I can assist with tasks such as opening apps...". They are sent with every message.
3. **Search by meaning is off.** `nomic-embed-text` was never pulled on the PC: 75 "embeddings unavailable"
   warnings in the worker log. Ari picks tools by shared words only, and the vault/knowledge search by meaning is
   skipped. The health check didn't say so.
4. **T2 is a coding model.** The chain is qwen3 8B -> qwen2.5-coder 7B, and harder asks ("explain", "compare",
   long messages) start on T2. qwen3:30b-a3b is installed but unused. (Model comparison below.)

## Research

- **Follow-up detection (device-directed speech).** Apple's work on follow-ups without a wake word uses an LLM
  given the previous exchange and the new words (plus how sure the recogniser was) to judge whether the user is
  talking to the assistant; it cut false alarms 20-40% at a fixed false-reject rate.
  https://arxiv.org/abs/2411.00023 ; multimodal variant https://arxiv.org/pdf/2403.14438
- **Agent memory.** Mem0 extracts facts and then decides add / update / skip against similar memories, so the
  store holds one current version of each fact (https://arxiv.org/abs/2504.19413). Newer variants go append-only
  and resolve at read time; for Ari's small fact list, updating near duplicates is the simpler fit.
- **Local models for 12 GB (Dec 2026).** Current guides put Gemma 4 12B (8 GB, tool calling, long context) as
  the default pick for 12 GB cards, with Qwen3.5 9B for long tool-calling sessions and Granite 4.2 8B as
  alternatives. None of these guides are tool-use benchmarks; verify on Ari's own tests before switching.
  https://www.promptquorum.com/local-llms , https://atomic.chat/blog/guides/best-local-llm-12gb ,
  https://www.binmage.com/best-local-llm/
- **Reason before the verdict.** For a yes/no judgement by a small model, asking for the reason first (the JSON
  field order is the order it is written) and a few worked examples made the follow-up judge go from 12/16 to
  16/16 on the same cases.

## What was built (5 packages, each with tests; apply in order)

All five together: the full test suite passes; on the real local model (qwen3 8B), offline, nothing run:

| Test | Before | After |
|---|---|---|
| Spoken asks (30 new cases: fillers, restarts, indirect asks) | 26/30 | 29/30 (the last is a kind reply to "today was rough", now accepted) |
| Built-in asks (43) | 43/43 | 43/43 |
| Scripted conversations (30) | 29-30/30 (the Tokyo one failed 5/5 in repeats) | 30/30, 68/68 steps |
| Follow-ups: you or the TV? (28 new cases) | every one answered (TV included) | 27-28/28, the user never ignored, p50 0.31 s |

1. **argus-ari-1-for-me: `feat(ari): stay quiet when a follow-up wasn't said to Ari`**
   - The listener marks a follow-up `heard.no_wake` when no "Hey Ari" was heard that turn and Ari wasn't just
     called (the Talk button, or "Hey Ari" alone); argusd passes that and the recogniser's confidence to `ari.think`.
   - `think.for_me()`: video and broadcast phrases ("thanks for watching", "subscribe", "stay tuned") are dropped
     with no model; 3 words or fewer, or Ari by name, are answered; anything else gets one small local-model call
     (FOR_ME prompt: what Ari said, what was heard, the recogniser's confidence; reason first, then the verdict).
     Fails open: no model means it is answered as before.
   - Not for Ari: no reply, the pill goes idle, and both turns are marked ignored. They don't show in the chat and
     never reach the next answer as context. The listener says nothing.
   - `python -m argus.ari.ari_eval --for-me` scores the 28 cases (3 heard for real, the rest never shown to the
     model as examples).
2. **argus-ari-2-facts: `fix(ari): keep only facts about you, one memory per fact`**
   - `not_a_fact()`: Ari describing itself ("I can help you with...", "as your assistant") and questions are refused
     by the remember tool (the model is told why) and never offered with "Want me to remember that?". The user's own
     first-person facts ("I prefer dark mode", "I can't eat peanuts") are kept.
   - A fuller wording of a fact already kept (every word of the old one in the new one) updates the older memory
     instead of adding a near copy. Anything else is a new memory: Mem0 asks a model to tell an update from a new
     fact ("brother Nimal lives in Galle" vs "brother Kasun lives in Galle"); without one, only the safe case merges.
     Style memories never merge with facts.
   - `GET /ari-memory` marks memories that don't look like facts about the user (`doubt`), so ids 3 and 4 can be
     found. Nothing is deleted automatically.
3. **argus-ari-3-health-embed: `fix(health): warn when the embedding model isn't pulled`**
   - Ari's health check gets a "search by meaning" row: a warning with `ollama pull nomic-embed-text`.
4. **argus-ari-4-switch-it-off: `fix(ari): turn it off after the torch means the torch`**
   - "turn it off" or "switch it back on" right after the torch or Do Not Disturb: the same switch, no model.
5. **argus-ari-5-offer: `fix(ari): offer the tools that fit messy, everyday asks`**
   - At most 6 offered tools of one kind, so "a new phone for 45k" reaches `money_advice` instead of 13 phone tools.
   - Everyday words: hear and listen mean music; afford, spend and budget mean money.
   - "now for Tokyo" after a search searches again with that part changed.
   - The 30 spoken cases join Ari's test set (the old 43 were all right, so they no longer showed weaknesses).

## Model comparison (models already on the PC, nothing downloaded)

| Model | Built-in asks | Conversations | You or the TV (16 + 14 cases) | Model step p50 |
|---|---|---|---|---|
| qwen3 8B (T1 now) | 43/43 | 30/30 | 16/16, 14/14 | 0.4 s |
| qwen3 30B-A3B (installed, unused) | 42/43 | 28/30 | 15/16, 14/14 | 1.3 s (first load 3+ min) |
| qwen2.5-coder 7B (T2 now) | 40/43 | 27/30 | 15/16, 14/14 | 0.4 s, p90 7.8 s (swapping models) |

qwen3 8B is the best model on the PC for Ari. T2 (qwen2.5-coder) is weaker, and harder asks ("explain",
"compare", long messages) start on it (`model_order`), with a model swap on top. The bigger qwen3 30B isn't better
on these tests and is 3 times slower, because it doesn't fit in 12 GB with Whisper and the voice loaded.

**Recommendation (Sas decides):** take T2 out of the chain (`models.chain: [T1]`, so hard asks also start on qwen3
and go to Claude when it can't answer; note the chain is shared by every plugin, not only Ari), or try a newer 12 GB
model as T2. Gemma 4 12B and Qwen3.5 9B are the
current picks for 12 GB cards; they need a download, so they weren't tried tonight. With either one pulled,
`ari_eval`, `--conversations` and `--for-me` give the comparison in a few minutes.

## Left for Sas

- Apply the packages in order, 1 to 6, and merge each one before applying the next: `apply` branches from a
  fresh main, and later packages contain shared files from earlier ones.
- `ollama pull nomic-embed-text` on the PC (0.3 GB): turns search by meaning on.
- Delete memories 3 and 4 in Helios (Ari > Memory): Ari's own words, sent with every message.
- T2: see the model comparison above.
- Watch the first days of the follow-up check: Helios > Runs shows each "for me?" step with its reason.
