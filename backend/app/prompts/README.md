# Voice prompt assets

The voice orchestrator loads `coaching/luna-practice.md` for each Luna practice decision.
Workshop excerpts, the latest state, language, and learner turn are passed separately as JSON.
The structured response contract lives in Python. The application validates citations and commands.
`presentation/diagram.md` is used for asynchronous SVG work. `conversation/b3.md` initializes the
native GPT-Live session and works alongside the common policy. B4 uses the committed text for synthesis.

Files are read at invocation time. With `APP_ENV=development` and `VOICE_INSPECT=1`, the loopback
frontend allows an explicit per-session opt-in to inspect prompt composition, provider calls, and
application outcomes. The prompt bundle includes a SHA-256 digest per fragment. Use sample data.
Inspection is transient and disabled by default. Production logs omit transcripts and prompt content.
