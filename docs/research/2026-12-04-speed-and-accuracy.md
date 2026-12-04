# Making SaySo faster and better at unclear sentences

2026-12-04. Nothing here is built yet.

## Measured on this Mac

From the event log (152 requests, including testing):

| Stage | Typical | Slow 1 in 10 |
| --- | --- | --- |
| Waiting for a pause (`pause_s`, currently 3 s; default 1.5 s) | 3000 ms | |
| Speech to final text | 256 ms | 323 ms |
| Instant command: act | 113 ms | 573 ms |
| Assistant: until first action | 528 ms | 1112 ms |
| Assistant: whole command | 1753 ms | 3200 ms |

- 68 of 112 routed requests went to the assistant. 15 of 52 assistant commands ended as
  failed (this includes questions SaySo asked back).
- About 10 menu reads and 13 screen reads in 52 assistant commands. Each costs one more model round.
- The model service reports no cached tokens. The instructions plus tools are about 1,800
  tokens, so prompt caching would gain little.
- Speech punctuation is off (spec, speech section), so commas never reach the router.
- App names match exactly or by alias only (`brain/apps.py`).

## Model comparison (small)

12 made-up requests, one run each, pretend Mac, `reasoning_effort=low`.

| Model | Right | Median | Slowest |
| --- | --- | --- | --- |
| glm-5.3-flash (current) | 11 | 1.39 s | 3.36 s |
| gemma-4-31B-it | 12 | 1.56 s | 5.65 s |
| gpt-oss-120b | 11 | 1.83 s | 3.48 s |
| qwen3.8-27b | 9 | 2.26 s | 7.30 s |

The one miss for glm and gpt-oss was "send it" with no earlier command, where asking is
defensible. Too small to justify switching.

## Speed, in order of payoff

1. **Shorter pause for complete commands.** If the live words already match a whole instant
   command ("new tab", "scroll down", "open Chrome"), run after about 0.6 s. Keep the long
   pause for dictation and open sentences. Saves up to 2.4 s at the current setting. No model.
2. **End-of-turn detection.** A small audio model judges whether you have finished, instead of
   a fixed silence. Smart Turn is open source (BSD-2), about 8 MB, tens of ms on a CPU.
   Needs ONNX Runtime in the app.
3. **Start thinking during the pause.** Send the live words to the model before the pause ends;
   use the answer only if the final words are the same. Never act before they are final.
   Saves roughly the 0.5 s first step.
4. **Replay what worked.** Remember (words, app) -> steps for commands with no free text, and
   replay without the model. All safety checks still run. Forget an entry when it fails or
   you say it was wrong.
5. **Send menus up front.** Put the front app's relevant menu items in the first request, so
   the assistant does not need a separate menu read.

## Accuracy on unclear sentences, in order of payoff

1. **A test set from real use.** Save transcripts for a few days, write down what each should
   do, and score every change against it. Without this, changes are guesses.
2. **Give the model more to go on.** Alternative transcriptions and word confidence from
   Apple, plus the window title, focused box and selected text. (More screen text would go
   to the model service.)
3. **Forgiving names.** When no app or site matches exactly, try sound-alike and near
   spelling ("cloud" -> Claude); act if there is one clear match, otherwise ask.
4. **Teach it once.** "No, I meant X" stores the pair, so the same mishearing resolves next time.
5. **Ask better.** Act at once if the step is easy to undo; ask with numbered choices if it
   is unclear and hard to undo.
6. **Send without punctuation.** "type hello send it" (no "and" or "then") is still typed as
   heard. Send these to the model to decide.
7. **Better speech recognition.** One third-party benchmark on macOS 26 found Apple's newer
   SpeechAnalyzer at 2-5% word errors against 9-16% for the API SaySo uses. It is Swift only
   (needs a small helper), and only its `DictationTranscriber` takes custom words.
   Cheaper first step: a custom language model (`SFCustomLanguageModelData`) for the current
   API; not tried or checked here.

## Reading

Seen through search summaries, not read in full. Check numbers before relying on them.

Turn-taking and early starts
- [Smart Turn (code and model)](https://github.com/pipecat-ai/smart-turn)
- [Speculative Interaction Agents](https://arxiv.org/pdf/2605.13360): 1.6-2.2x faster with
  early tool calls, holding back sensitive ones
- [Speculative execution in an on-device voice agent](https://arxiv.org/pdf/2610.07641)
- [When early tool intent stops changing](https://arxiv.org/html/2606.20113): no gain if the
  deciding word comes last

Reuse and caching
- [Agentic Plan Caching](https://arxiv.org/pdf/2506.14852): 27% lower latency on its workloads
- [SkillDroid: compile once, reuse](https://arxiv.org/pdf/2604.14872)
- [Executable agentic memory for GUI agents](https://arxiv.org/pdf/2605.12294)
- [OSWorld-Human](https://arxiv.org/html/2506.16042v1): model calls dominate agent latency,
  and agents take more steps than needed

Unclear requests
- [Structured uncertainty guided clarification](https://arxiv.org/html/2511.08798v1): better
  coverage with fewer questions
- [Learning to ask](https://arxiv.org/pdf/2409.00557)
- [Ask early, ask late, ask right](https://arxiv.org/html/2605.07937)
- [LLM correction with N-best lists](https://arxiv.org/html/2409.09554v2)

Projects to look at
- [macos-use](https://pypi.org/project/macos-use/): accessibility-tree agent
- [MacOS-MCP](https://github.com/CursorTouch/MacOS-MCP): accessibility tool layer
- [Talon](https://talonvoice.com/dl/latest/changelog.html): the established voice control
  tool; strict command and dictation modes
- [Apple speech benchmark (third party)](https://www.developersdigest.tech/blog/apple-speechanalyzer-vs-whisper-benchmark)
- [Contextual words and SpeechAnalyzer (forum)](https://developer.apple.com/forums/thread/801877)
