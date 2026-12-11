# AfterClass

**Learning doesn't end when the workshop does.**

AfterClass is a voice-first learning companion that helps people turn what they learned in a human-led workshop into a skill they can practise on their own.

Built for the Scaler × Wispr Flow **India Runs on Voice** hackathon under the **Inclusive Education** theme.

## The experience

- **Ask & Recall** — Revisit workshop material, clarify concepts, and reconnect with the instructor’s techniques through text or voice.
- **Practise & Grow** — Work through an activity step by step. With voice enabled, get hands-free guidance and think aloud while you work. After practice, reflect and save a learning journal that can inform your next attempt.

Two illustrative workshops are included: origami foundations and pour-over coffee. The responsive interface works on phones and tablets. Voice coaching supports English, Hindi, and Hinglish.

## Quick start

With Docker and Docker Compose v2 installed, run this from the repository root:

```sh
docker compose up
```

Open [http://localhost:3000](http://localhost:3000). No API keys or `.env` file are required. The app initializes its SQLite database and sample workshops automatically. Learning history persists across ordinary restarts.

Without keys, you can browse both workshops, ask text questions about the workshop material, complete practice steps using the on-screen controls, and save a reflection journal.

## Enable live voice

Copy [`.env.example`](.env.example) to `.env`. Add or uncomment `VOICE_PIPELINE` and the credential variables for the mode you want to use.

| `VOICE_PIPELINE` | Experience | Required credentials |
| --- | --- | --- |
| `b3` | Native GPT Live voice | `OPENAI_API_KEY` |
| `off` (default) | Text and on-screen controls | None |

Run `docker compose up` again to apply the configuration, then allow microphone access when starting voice.


## Local demo profiles

Run `docker compose -f docker-compose.yml -f compose.dev.yaml up --build` and use the profile icon to switch among Aanya Sharma, Rohan Iyer and Meera Kulkarni. Each browser gets its own demo histories. Choose **My practice** to return to your ordinary local learner. The profiles are disabled by default. Set `AFTERCLASS_DEMO_PROFILES=1` for local Compose if you want the profiles without the inspection and device preview overrides.
