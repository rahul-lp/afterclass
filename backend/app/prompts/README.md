# Active prompts

| Flow | Markdown files in order |
| --- | --- |
| B3 standalone voice Q&A | `recall/live.md` |
| B3 guided practice startup | `conversation/practice-live.md` |
| Luna practice turn | `coaching/luna-practice.md` |
| Luna reflection and journal | `common/coaching.md`, `coaching/wrap.md` |
| Typed recall with OpenAI | `common/coaching.md`, `recall/answer.md`. `common/afterclass.md` is included in the JSON input. |
| Generated step diagrams | `presentation/diagram.md` |

The session and turn builders in `app/modules/voice` assemble workshop and learner context. The structured output models live in `reasoning.py` and `answers.py`.

Prompt files are read when used. The development Compose override mounts them read-only into the container and enables opt-in inspection. Use demo data when inspecting full prompts. Production inspection defaults to off.
