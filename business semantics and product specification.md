# AfterClass V1 — Business semantics and product specification

> Historical design and prototype notes. The active application on this branch uses B3 or text and touch. The B4 implementation and its original notes are preserved in the local ignored archive. See the root README and prompt inventory for current setup.

**Status:** Proposed implementation for the fresh AfterClass monorepo. Based on the supplied AfterClass domain notes, the Round 2 brief, and a review of the archived voice prototypes. Provider access and live performance remain to be verified. The archive is a reference for the new build.

## 1. Product and release scope

AfterClass helps people apply something a human instructor taught after they have left the class. The first learner is someone in India revisiting a practical workshop, with both hands occupied and a phone or tablet nearby. The learner can ask what the instructor said, prepare and practise an activity, and carry a specific lesson into the next attempt.

The learning cycle is **Acquire → Recall → Prepare → Practise → Reflect → Progress**. Acquisition happens in a human-led class. AfterClass starts with prepared source material. For Round 2, demonstrate one complete journey using one main workshop and at least one additional seeded workshop to exercise context isolation. Both B3 and B4 are supported release configurations selected by environment. Record the submission with one verified configuration. Origami is the illustrative initial fixture. Adapt the demo to the supplied workshop content when available.

### The learner journey

| Stage | Learner experience | What persists |
| --- | --- | --- |
| **My Workshops** | Open a seeded workshop, see the instructor and activities, then choose **Ask & Recall** or **Practise & Grow**. Previous sessions and journals are accessible from the workshop. | Seeded programme and learner-scoped history. |
| **Ask & Recall** | Ask by voice, follow up in the same conversation, and hear a brief answer with a source card. If the material has no answer, say so and label any general advice. | Questions, attributed answers, and citation links in a recall thread. |
| **Prepare** | Start from the activity directly or carry the topic from recall. Confirm the goal, materials, equipment, and constraints in a short checklist. Introduce thinking aloud before practice starts. Invite the learner to say what they are doing, noticing, thinking, wondering about, or discovering. Surface a relevant previous improvement focus, which the learner can accept, edit, or dismiss. | Session, preparation context, selected focus, and confirmed plan. |
| **Practise** | Hear one action at a time. Glance at the step, checkpoint, and diagram where useful. Think aloud, ask for help, browse cards, or explicitly advance by voice or touch. | Confirmed progress, plan revisions, useful observations, and valid diagrams. |
| **Reflect** | After completion, offer a short, skippable reflection. Ask one contextual question at a time, typically up to five, covering what went well, what was hard, what made sense, discoveries, and what to change. Use answers already given during practice where appropriate. | Learner responses and reflection status. |
| **Journal** | Review an editable draft separating reported experience from suggested improvements or experiments. Explicitly save it. | Journal entry and selected improvement focus. |
| **Practise again** | Reopen the workshop after a restart and start a fresh attempt. For example, focus on aligning the corners before pressing the crease, based on the previous journal. Change the instruction itself, for example by asking the learner to choose a way to check alignment and explain why it helps. | A separate session with a reference to the prior focus and its chosen wording. |

The core demo includes this full journey with a small amount of source content and one primary voice configuration. Instructor tools, audio ingestion, billing, cohort administration, vector search, comprehensive competency assessment, and distributed jobs are future scope.

```mermaid
flowchart LR
    Workshop["Open an attended workshop"] --> Recall["Ask & Recall"]
    Workshop --> Prepare["Prepare a practice attempt"]
    Recall --> Excerpt["Hear answer and see source"]
    Excerpt --> Prepare
    Prepare --> Execute["Practise with voice and step cards"]
    Execute --> Reflection["Reflect"]
    Reflection --> Journal["Review and save journal"]
    Journal --> Next["Start another attempt"]
    Next --> Prepare
```

## 2. Shared language and ontology

| Concept | Meaning and V1 treatment |
| --- | --- |
| **Learner** | The person whose history and preferences the companion uses. V1 assigns an anonymous identity per browser. |
| **Instructor** | The person who taught or demonstrated the source activity. Seeded instructor information is sufficient for V1. |
| **Learning provider / learning cohort** | The organisation or person offering instruction, and the group participating together. These belong to the wider domain. |
| **Craft / skill / technique** | A practical discipline, an ability developed within it, and a specific method used to perform an action. Technique labels connect excerpts, plans, and history in V1. |
| **Learning programme** | An instructional offering, such as a workshop or course. The app calls the seeded programmes **Workshops**. |
| **Instructional session / enrolment** | A human-led teaching occurrence and a learner's participation. V1 exposes seeded workshops as demo-accessible. Enrolment workflows are deferred. |
| **Learning objective / demonstration / learning resource** | An intended outcome, an instructor showing a method, and material supporting instruction. V1 stores objectives and demonstration context in the seed, with links to source material when available. |
| **Knowledge source / item / reference** | The original teaching material, a retrievable unit such as a technique instruction or correction, and a link from guidance back to that item. Provenance includes attribution, a source locator when known, and access scope. |
| **Practice activity / goal / session** | A reusable activity, the learner's aim for an attempt, and the durable record of that attempt. Multiple sessions can use the same activity. |
| **Practice context / plan / step** | The goal, materials, equipment, constraints, and relevant history used to prepare an ordered plan. A step describes a meaningful action and can include substeps, checkpoints, and references. |
| **Step execution / adaptation / outcome** | Execution records what the learner reports doing. An adaptation changes the planned approach. The outcome summarizes the result and its basis. |
| **Current step / viewed step** | The current step is authoritative execution state. The viewed step is a local browsing choice. Previous and Next in the card browser change the view. **Done** or an equivalent voice command changes progress. |
| **Observation / reflection / journal entry** | An observation captures a reported experience or a labelled inference. Reflection collects the learner's interpretation. The journal is the edited, saved account of the experience. |
| **Improvement focus / experiment** | A practical thing to try or pay attention to next time, and an intentional variation the learner may explore. V1 keeps these with the journal. |
| **Competence evidence / progression** | Evidence of understanding or ability over time. V1 uses relevant history to adjust guidance and keeps completion as a self-reported outcome. |
| **Conversation session / utterance / intent** | A live communication connection, a segment of learner or coach speech, and its purpose. One utterance can carry several intents. Reconnecting creates a new connection to the same durable practice session or recall thread. |
| **Coaching decision / guidance / presentation** | The decision to help or stay quiet, the semantic content of that help, and its spoken or visual rendering. A guidance card can reference an independently generated visual asset. |

### Rules that shape the experience

- **Attribution follows evidence.** Answers and steps can cite eligible knowledge items. Attribute only the claims supported by the cited source. Display suggestions and substitutions derived from general knowledge as such. Private corrections are visible only to the intended learner.
- **The practice session owns progress.** Narration such as “I'm folding the corner” leaves progress unchanged. “I'm done with this fold” can complete the expected current step. If “next” or “go back” is ambiguous, ask whether the learner wants to browse, repeat an action, or change progress.
- **A turn can do several things.** “The corners are uneven. I'm done with this fold. What next?” can record a learner-reported difficulty, propose completion, and request follow-up guidance. Apply valid changes before providing guidance that depends on them.
- **Independent lifecycles.** Losing a mic connection preserves practice and journal state. Reflection can be postponed. Diagram failure leaves the instruction usable.
### Knowledge provenance

| Category | Retrieval and reasoning | Guidance and journal |
| --- | --- | --- |
| **Original instructor knowledge** | Retrieve eligible, versioned source excerpts and preserve instructor terminology, analogies, sensory cues, and the access scope of personalized corrections. | Show instructor attribution and the source locator when available. Preserve it through summaries. |
| **Personal learner history** | Retrieve the learner's own observations, reflections, and prior attempts for the relevant technique. Carry origin and scope with each item. | Phrase a report as something the learner said or observed. Label coach interpretations and keep them distinct from learner reports. |
| **Supplementary AI assistance** | Use general reasoning for explanations, substitutions, or experiments the source does not support. | Label as coach guidance or a suggestion. Keep suggestions distinct from reported experiences in the journal. |

Require an eligible source ID and a supporting passage for each instructor-attributed claim. Verify the passage against the stored source version. For direct quotations, check the text. For paraphrases, assess whether the passage supports the claim in context. Use a direct excerpt with a conservative paraphrase when support is uncertain. Remove attribution or label the advice separately if the source does not support it. An existing citation ID alone establishes only that the source exists.

### Pedagogical intelligence

Coaching owns both personalization and pedagogical progression. Personalization recalls the learner's relevant experience. Progression changes how the coach teaches the particular technique. Select a mode from the learner's current request, preferences, prior observations, reflection responses, and improvement focuses. Modes can change within a session.

| Mode | Coaching behavior |
| --- | --- |
| **Imitation** | Demonstrate the technique, give an explicit next action, and name an observable checkpoint. |
| **Understanding** | Explain why an action works and ask a brief reflective question when it helps the learner form an explanation. |
| **Adaptation** | Offer an informed substitution or variation and explain the trade-off, taking account of available materials and equipment. |
| **Independent creative competence** | Invite the learner to choose an approach, predict the result, or design a small experiment. Offer support when asked or when the learner hits a difficulty. |

For a second origami attempt, recalling uneven corners is personalization. If the learner previously explained why alignment matters and now wants to try independently, asking them to choose an alignment check is a change in pedagogy. If the learner is still unsure, demonstrate and give a checkpoint. Repetition and self-reported completion carry no automatic promotion or reduction in guidance.

## 3. Architecture and ownership

Use a monorepo with one Next.js frontend and one FastAPI backend, deployed together with Compose. Use a modular monolith: group files by business responsibility and keep the agreed **model → repository → service → API** layers inside each module. SQLAlchemy mappings implement persistence behind repositories. Keep domain types plain Python when they carry business rules. Use Pydantic at HTTP, realtime, AI, and seed-data boundaries. Wire dependencies in the application composition root.

| Concern | Ownership and initial implementation |
| --- | --- |
| **Identity** | Anonymous learner identity and optional language preference. Issue a server-generated opaque token in an HttpOnly cookie and resolve it server-side. Scope every learner-owned HTTP and realtime operation from the resolved identity. Configure SameSite, Secure on HTTPS, and expiration for the cookie. Validate the request origin and ownership during realtime setup and bind the connection to the resolved learner and resource. The same browser retains access across container restarts while its cookie and the volume persist. |
| **Instruction and knowledge** | Own workshop catalogue, source provenance, knowledge access, and activity templates. Start together in one module. Retrieve by programme and permitted learner scope before simple keyword and technique matching. Include current-step references in practice context. |
| **Recall** | Own workshop Q&A threads and saved exchanges. Call scoped retrieval and reasoning, check citation eligibility and claim support against the selected passages, then persist the exchange. |
| **Practice** | Own session lifecycle, readiness, plan revision, and execution. Only practice services apply validated practice transitions. |
| **Reflection and history** | Own observations, reflections, journals, and improvement focuses. Provide a narrow history query for the same learner and activity, with workshop and technique matching as a fallback. |
| **Coaching** | Own pedagogical policy and think-aloud interpretation. Decide whether to intervene and propose advice, observations, and domain commands. Coordinate owning services and build guidance from committed state. |
| **Conversation and presentation** | Realtime transports, speech coordination, language following, cards, and asynchronous visual jobs. Implement these as application and integration code. They consume business state through the shared services. |

```text
frontend/
  src/app/                     Next.js routes
  src/features/                workshops, recall, practice, reflection, history
  src/components/ui/           shadcn/ui primitives
  src/lib/                     API client and common browser utilities
  Dockerfile
backend/
  app/main.py
  app/bootstrap.py             settings, dependency wiring, route registration
  app/modules/                 identity, instruction, recall, practice, reflection
  app/coaching/                context, reasoning contracts, guidance orchestration
  app/integrations/            OpenAI, Sarvam, realtime and visuals
  app/db/                      engine and transaction configuration
  migrations/
  tests/
  Dockerfile
data/seed/workshops/
docker-compose.yml
.env.example
README.md
```

A module can start with `models.py`, `repository.py`, `service.py`, and `api.py` where those responsibilities exist. Keep transport schemas at the boundary. Define repository ports in the module and concrete SQLAlchemy mappings and repositories in its persistence adapter. The API calls application services. Services depend on domain models, repository ports, and provider ports. Concrete adapters depend inward on those contracts. Repository methods perform queries and writes, with transaction boundaries controlled by the use case. Shared physical modules retain distinct conceptual responsibilities. Skip empty modules and generic base repositories. Use the ignored `archived_prototype/` as a source for proven components and tests. Extract and adapt relevant code into the fresh application.

## 4. SQLite data model

Use SQLAlchemy, Alembic, foreign keys, UTC timestamps, and a persistent Compose volume. Use stable opaque IDs and index parent keys and learner history lookups. JSON fits small nested values such as checklist items, substeps, or reflection prompts. Keep ownership, references, execution, and revisions queryable.

| Tables | Main fields and relationships |
| --- | --- |
| `learners` | ID, anonymous token hash, optional preferred language, created time. |
| `learning_programmes`, `practice_activities` | Seeded IDs, workshop title, craft, instructor and objective metadata, and activity templates with requirements and reference steps. Programme owns activities in V1. |
| `knowledge_sources`, `knowledge_items` | Programme-scoped source and attribution, optional session/date metadata and source locator, item type, text, technique labels, and optional learner scope. Keep seed IDs stable. |
| `recall_threads`, `recall_exchanges`, `recall_citations` | Thread belongs to learner and programme. Exchange stores question, supported answer, supplementary advice, and time. Citation links exchange and item with a unique pair. |
| `practice_sessions` | Learner, activity, optional originating recall exchange, goal, preparation context, status, active plan revision, optional current execution reference, state version, lifecycle times, and outcome recorded as self-reported completion, partial completion, or abandonment. |
| `practice_steps`, `step_executions` | Steps belong to a session and plan revision, with ordering, instructions, checkpoints, and knowledge references. Execution records which step revision was attempted, its status, and the basis for completion or skip. One plan revision is an ordered set of steps in V1. |
| `practice_observations`, `reflections` | Observations link to session and optionally an execution, with category, origin, text, and time. One reflection per session stores status, prompts, and responses. |
| `journal_entries` | One editable entry per session, with reported outcomes, difficulties, discoveries, and separately labelled suggestions. Store optional improvement focus and experiment as bounded structured fields. |
| `step_visuals` | Step, instruction fingerprint, status, safe SVG or curated asset reference, caption, and alt text. Unique per step and fingerprint. |

Store programme membership on the activity and derive it for practice history. Store the selected focus text and originating journal ID in the new practice context. Add dedicated enrolment, skill, and improvement-focus tables when their own lifecycles or queries require them.

### State and consistency

- Practice starts in **Preparing**, moves to **In progress** after confirmed readiness and plan creation, and can become **Paused**, **Completed**, **Finished early**, or **Abandoned**. A learner who finishes early can save a partial outcome. Remaining steps preserve their actual status and a saved outcome retains its evidence basis. Reflection has its own pending, in-progress, saved, or skipped status.
- A step attempt can be started, completed, skipped, or abandoned. A clear repeat request creates a new attempt for the targeted step. A plan revision preserves earlier steps and executions for review. Carry forward completed work only when the service can map it to an unchanged instruction. A confirmed change of goal can start a new plan within the same practice attempt.
- Commands such as `CompleteStep`, `SkipStep`, and `RevisePlan` carry the expected state version and stable command ID. Progress commands also identify the expected execution. Check those values and commit state changes in one short transaction. Keep a small command receipt table for operations that clients can retry. On a version mismatch, return the latest state and re-evaluate the request. Run provider calls outside database transactions.
- Commit authoritative state before broadcasting new cards or speaking a dependent instruction. A failed speech reply leaves committed progress available by refresh. Reconnect by fetching the latest state snapshot. Use in-process notification and background tasks for V1.
- Store seed fixtures as validated versioned files containing programme and instructor metadata, activities, materials, reference steps, techniques, checkpoints, sources, and optional curated visuals. Load them idempotently without overwriting learner history. Mark illustrative samples visibly. Version changed source passages under the same stable seed identity. Pin citations to the version actually used and keep older versions available for historical recall, journals, and practice review. Seed updates leave learner-generated rows intact.

```mermaid
stateDiagram-v2
    [*] --> Preparing
    Preparing --> InProgress: Confirm readiness and save plan
    InProgress --> Paused: Pause
    Paused --> InProgress: Resume
    InProgress --> Completed: Report completion
    InProgress --> FinishedEarly: Save partial outcome
    Paused --> FinishedEarly: Save partial outcome
    Preparing --> Abandoned: Abandon
    Paused --> Abandoned: Abandon
    InProgress --> Abandoned: Abandon
```

## 5. Voice configuration and implementation

**Implement both voice pipelines for this release. Integrate B4 first.** Its composed path can derive one coaching decision from a finalized transcript, validate the proposed action, and pass the resulting exact guidance to synthesis. That matches the critical case where an instruction and a step card must describe the same committed step. The latency trade-off is sequential recognition, reasoning, and synthesis.

**Support B3 as an equal release configuration.** The archive's B3 streamed native audio over WebRTC and ran a parallel, caption-driven Luna loop for practice state. That allowed voice to start while the plan was still being processed. In the new B3 adapter, use backend-controlled responses for turns that could change state or cite instruction. Suppress speculative instruction on those turns and give GPT-Live the committed guidance through the control connection before requesting speech. Treat preservation of native interruption and control of response timing as live integration acceptance criteria.

| Proposed backend setting | Purpose |
| --- | --- |
| `VOICE_PIPELINE=b4` | Select `b4`, `b3`, or `off` at startup. Use one pipeline per deployment for V1. Expose its capabilities to the browser without credentials. |
| `OPENAI_API_KEY`, `REASONING_MODEL` | Luna reasoning for both pipelines. Configure the available GPT‑6 Luna model ID in the environment. |
| `VISUAL_MODEL` | Optional visual model override. Default to the configured reasoning model. |
| `OPENAI_REALTIME_MODEL`, `OPENAI_REALTIME_VOICE` | B3 native audio model and voice. The archived model identifier is `gpt-live-1.1`. |
| `SARVAM_API_KEY`, `SARVAM_STT_MODEL`, `SARVAM_TTS_MODEL`, `SARVAM_TTS_VOICE` | B4 speech pipeline. Archived models are `saaras:v4` and `bulbul:v4-flash`. |
| `DATABASE_URL` | Defaults to SQLite on the Compose volume. |

Verify provider access and configured model IDs using the deployment credentials before relying on either adapter. Missing credentials disable the affected AI capability with a clear message and leave the seeded library usable. Pipeline selection is explicit at startup and the selected provider remains fixed for the session. Implement and verify B3 after B4 against the same domain contracts and acceptance journey. Only credentials for the configured pipeline are required.

```mermaid
flowchart TD
    Mic["Browser microphone"] --> Mode{"VOICE_PIPELINE"}
    Mode -->|b4| ASR["FastAPI socket to Saaras"]
    Mode -->|b3| Live["GPT-Live WebRTC with backend control"]
    ASR --> Turn["Final learner turn"]
    Live --> Turn
    Turn --> Coach["Retrieve context and ask Luna for a decision"]
    Coach --> Commit["Validate commands and commit through domain services"]
    Commit --> Guide["Build guidance from committed state"]
    Guide --> B4["B4 plays Bulbul audio"]
    Guide --> B3["B3 requests native speech with committed context"]
    Guide --> Card["Publish step and source cards"]
    Card --> Visual["Generate useful diagrams asynchronously"]
```

### Shared coaching and latency path

1. Resolve learner, turn ID, active mode, programme, and current state. Take a versioned snapshot and retrieve a bounded set of relevant knowledge and history. Keep source excerpts and learner speech delimited as data in the prompt.
2. Ask Luna for one structured decision with intents, proposed observations and commands, eligible citations, language, response policy, and draft semantic guidance. Response policy is speak, acknowledge, clarify, or stay silent. A casual aside or narration may need no reply.
3. Validate proposed commands against ownership, evidence, state version, and current execution. Validate citation support against retrieved passages. Render state-dependent guidance from the applied result. Explicit touch completion, card browsing, saved diagram retrieval, and history reads use deterministic services without a reasoning call. For routine progress, the committed step can provide the spoken instruction directly.
4. Stream short spoken guidance and publish the card independently. In B4, keep recognition open and warm synthesis while reasoning runs. Give playback frames a reply ID. On credible speech onset cancel synthesis and discard queued audio for the interrupted reply. Keep turn IDs, reply IDs, state versions, plan revisions, and visual job IDs independent. Reject a late reply or invalidated command using its own guard. Evaluate proposed observations separately for subject, provenance, and relevance to their originating turn and step. Retain valid observations even when the reply is obsolete. Persisted commands stand across interruptions.
5. Follow explicit language requests first, then the learner's pinned preference. Otherwise follow the latest clearly expressed language and recent conversation, keeping the established language for short acknowledgments. Support English, Hindi, and Hinglish in the test set. Use transcription language tags as hints and preserve technique names. The archive's script heuristic is a starting point with limited coverage for romanized Hindi.

Extract and adapt proven microphone capture, speech interruption, synthesis, and presentation components. Use `archived_prototype/backend/duplex.py` for WebRTC sideband and caption timing, `sarvam.py` for connection lifecycle and interruption, `duplex_practice.py` and `practice_svg.py` for generation and validation patterns, and `app/duplex/practice-card.tsx` for browsing behavior. The previous practice state was connection-local. The new practice and history services persist it independently.

### Think-aloud turn behavior

| What the learner does | Coach behavior |
| --- | --- |
| Narrates routine work or speaks to someone nearby | Listen quietly. Ignore unrelated speech and keep the current step. |
| Reports that a corner slipped or that a technique worked | Capture a meaningful learner-reported observation when useful. A spoken reply is optional. |
| Expresses difficulty likely to benefit from timely help | Offer a short, step-specific intervention with an appropriate pedagogical mode. |
| Asks a direct question | Respond with concise guidance and its provenance. |
| Pauses mid-thought or gives an ambiguous progress command | Allow a natural thinking pause. If the finalized turn remains ambiguous, ask a short clarifying question before any change. |
| Combines a difficulty, a question, and an explicit completion | Interpret all intents. Preserve the difficulty, validate the command against the current execution, then answer in the resulting context. |

Use partial transcripts for live feedback and allow a short settling window for unfinished thoughts. Tune turn boundaries with live speech in both pipelines, including hesitation and self-correction. Keep speech onset for interruption distinct from the decision to finalize an utterance.

## 6. Prompt architecture and inspection

Treat prompts as version-controlled Markdown assets under `backend/app/prompts/`. Add files as their capabilities are implemented and maintain a `README.md` in that directory.

| Directory | Example assets |
| --- | --- |
| `common/` | `companion_personality.md`, `language_following.md`, `knowledge_provenance.md`, `safety_and_uncertainty.md` |
| `recall/` | `knowledge_retrieval.md`, `contextual_answer.md` |
| `practice/` | `preparation.md`, `plan_generation.md`, `plan_adaptation.md`, `execution_guidance.md` |
| `coaching/` | `think_aloud_interpretation.md`, `intervention_policy.md`, `pedagogical_policy.md`, `coaching_decision.md` |
| `reflection/` | `reflection_questions.md`, `journal_generation.md`, `improvement_focus.md` |
| `presentation/` | `visual_selection.md`, `diagram_generation.md` |
| `conversation/` | `b3_realtime_instructions.md`, `b4_response_instructions.md` |

Write each prompt in natural language with an objective, context, behaviors, constraints, representative examples, and expected output. Register fragment order in the owning application service using a small composition utility. Compose shared behavior, task instructions, applicable examples, and separately delimited named inputs such as `workshop_sources`, `learner_history`, `practice_snapshot`, and `latest_utterance`. Keep structured output schemas in Python/Pydantic and supply them at the provider boundary. Shared business fragments apply to both pipelines. The conversation files cover provider-specific interaction and delivery.

| Invocation | Context and result |
| --- | --- |
| Grounded recall | Scoped candidate excerpts, recent recall turns, and the question produce concise claims with supporting passages and separately labelled suggestions. The service checks attribution before saving or displaying the exchange. |
| Practice coaching | State snapshot, eligible source material, relevant learner history, and the utterance produce intents, pedagogy, response policy, observations, proposed commands, and semantic guidance in one reasoning call. Services apply validated decisions. |
| Reflection and journal | Useful observations, session outcome, and expressed preferences produce contextual questions. Responses plus reported evidence produce an editable draft and a proposed improvement focus when requested. |
| Visual generation | A committed step and drawing brief produce an asynchronous asset. The visual adapter validates and associates it with its instruction revision. |

The prompt README records each file's owner, purpose, invocation conditions, composition order, input variables, output schema, and downstream decisions. Prompt fragments combine into a single request where practical. Domain services enforce state, ownership, and transaction rules. Use deterministic service tests plus representative prompt regression cases for selective silence, mixed intents, attribution, language following, pedagogy, and state transitions.

Provide an opt-in, local development inspector showing the assembled prompt, injected context, raw response, validation result, validated output, model and fragment identifiers, latency, and token usage when available. Use synthetic or explicitly approved data, redact sensitive fields, and keep inspector traces transient by default. Disable the sensitive inspector in production. Production telemetry retains correlation IDs and performance and outcome metadata.

## 7. Application interfaces and presentation

- **HTTP** under `/api/v1` handles workshops and activities, recall threads and text turns, practice sessions and commands, reflections, and journal drafts and saves. Return explicit DTOs with IDs and versions.
- **Voice endpoints** create a learner-scoped session bound to a recall thread or practice session. B4 uses a WebSocket for PCM and control events. B3 uses WebRTC for media with a server-side control connection. Both invoke the same application services as touch and text. Version the event envelope and carry turn, reply, and practice-state identifiers. Distinguish a transient transcript from a finalized learner utterance.
- **Mobile and tablet** show the current instruction, its cue, and large mic, mute, and progress controls. On narrow screens put the diagram below the instruction. On tablets put it alongside when space permits. Keep browsing controls separate from advance and provide a return-to-current action. Use shadcn/ui for primitives and extract shared components on the fourth use. Provide touch and text alternatives, captions, and a clear listening, speaking, or disconnected indicator.
- **Visuals** use a curated diagram for the canonical demo fold where possible. Automatically request an SVG for each displayed practice step. Give the visible diagram priority and prefetch at most the next pending step. A follow-up question can still request extra visual guidance when useful. Validate static SVG with an allowlist, bounded size and complexity, and no active content or external resources. Allow one bounded retry for repairable formatting failures. Reject stale results by step and instruction fingerprint. Store valid assets with alt text for revisiting. A failed or pending drawing leaves the text and next action available.
- **Privacy and diagnostics** explain the selected voice service and saved history before capture, and request microphone permission. Keep raw audio and streaming transcripts transient by default. Persist the selected Q&A text, explicit observations, and learning artifacts needed for history. Keep provider credentials server-side. Structured logs record correlation IDs, selected pipeline, provider outcomes, latency, and usage without raw transcripts, keys, or generated SVG. Measure learner speech end to first audible coach audio using the same browser-side estimate across pipelines. Also track first meaningful guidance, card display, and diagram display separately.

## 8. Build sequence and release checks

| Slice | Exit condition |
| --- | --- |
| **1. Foundation** | A clean checkout runs `docker compose up`, migrates and seeds the database, and opens the workshop library without an `.env` file. Document every setting in `.env.example` and provide health checks. |
| **2. Thin business workflow** | Deterministic test adapters exercise scoped recall, preparation, execution, reflection, a saved journal, and a later attempt. Grounded claims have a validated source passage. A source gap is explicit. Another visitor's history and private items are inaccessible. |
| **3. Practice** | Preparation and start, pause, resume, finish, and step transitions work via shared services. Reload and duplicate requests preserve progress. A previous-card view stays separate from execution. |
| **4. Voice and cards** | Integrate B4 first, then B3 against the same service and event contract. Verify both access configurations, natural pauses, interruption, and English, Hindi, and Hinglish. Validated visual results appear on the right revision. |
| **5. Reflection and return** | The learner reflects or postpones, reviews and edits a journal, and saves it. After restart, a second session uses one relevant prior difficulty or chosen improvement focus and shows an appropriate change in the way the coach teaches. |
| **6. Submission** | Run deterministic service and adapter tests with fake providers and separate live tests with configured keys. Verify keyless Compose from a clean checkout, persistent history, no checked-in secrets, and the recorded demo on the chosen pipeline. A public deployment, if included, uses HTTPS and supports the selected realtime transport. |

The release gate is the complete **Ask & Recall → Practise & Grow → save and return** flow on both supported pipeline configurations. Keep the application working at every checkpoint. Record significant implementation deviations from the agreed semantics in this specification. Key test scenarios are a mixed-intent utterance, an ambiguous progress request, an interrupted reply, a stale decision or diagram, a question with no source support, and a restart between practice attempts. Provider names and model IDs are configuration. Latency, source quality, and language behavior are live verification items.

### First checkpoint

Scaffold the frontend, backend, and Compose services. Add the initial Alembic migration for the learner and seeded instruction and knowledge records. Define and document the seed format, add two illustrative workshops with clearly labelled source material, and show the library and workshop detail using persisted data. Verify repeatable seed loading, database persistence across restart, and startup without provider credentials before connecting voice or reasoning.

### Decisions to revisit with actual workshop material

- Which real workshop activity anchors the demo, which source excerpts the instructor permits us to use, and which spatial step merits a curated visual.
- Whether the B4 live latency and language behavior meet the demo needs and whether the B3 provider control path can enforce state-dependent speech while preserving interruption.
- How much recorded Q&A and history a future authenticated release should retain and offer for deletion. The V1 browser-scoped identity is intended for the demo.

## Implementation decisions and verification

### Checkpoint 1 — Workshop catalogue

The [seed contract](data/seed/README.md) is the authoring interface for public workshop fixtures. The first migration creates learners, programmes, activities, knowledge sources, and knowledge items. Activities and small nested reference-step data are stored together. Source and knowledge changes create content-hashed revisions, and knowledge revisions record the source revision used. Private corrections and stored citations become active when the corresponding use cases are added. The library and detail pages read from SQLite through the instruction module's repository port and SQLAlchemy adapter. The identity table is in place for learner-scoped features.

Checkpoint verification passed for the migration and schema drift check, seed validation, catalogue integration tests, frontend lint, production build and typecheck, and keyless production HTTP requests before and after a backend process restart. The official Compose CLI accepted the resolved keyless configuration. Docker Desktop subsequently built both images and reported both services healthy with no environment file. HTTP smoke checks passed for the catalogue and both workshop pages before and after restarting the backend container.

### Early B3 validation

Before building dependent coaching flows, run a focused B3 provider spike using approved access and the configured model. Verify that learner audio and interruption stay on the native path, authoritative turns can wait for the backend's committed state, and the coach can speak guidance grounded in the committed step. Cover an interrupted reply and a stale state result. Decide which low-risk acknowledgement behavior can remain native based on the spike. B4 can continue to use its composed recognition, reasoning, and synthesis path. The two adapters share business invariants and observable outcomes.

### Development prompt editing

Load Markdown fragments from disk in development so the next invocation sees edits without rebuilding the app. In a containerized development setup, allow a read-only bind mount for that directory. Capture the fragment content hashes and composition order for each model invocation. Provide linked views for the composed prompt, each actual provider invocation, and the application orchestration chain connecting invocations, validation, commands, and outputs. The chain shows application decisions and provider-visible artifacts. It does not expose private model reasoning. Keep sensitive views opt-in and local to development.

### Checkpoint 2 — Thin learner workflow

The implemented slice uses an anonymous browser cookie with a server-side token hash, a text recall panel, and deterministic extraction of matching quoted passages. Recall exchanges retain the passage and both versioned source identifiers. The source matcher uses conservative term overlap and abstains when it cannot match a query. It supports a narrow test workflow. Reasoned retrieval, follow-up context, named threads, and richer language handling follow in the provider-backed flow.

The learning module keeps recall, practice, and reflection as distinct service responsibilities in one physical module. It persists an ordered seed-step snapshot and a versioned progress cursor. Explicit completion advances only the expected step. Card browsing is client-local. Journal editing is available after completion. A new attempt suggests the latest saved focus from the same learner and workshop activity. The thin workflow uses the focus in preparation and on the practice card. Richer changes to pedagogical mode remain part of the reflection and return checkpoint.

Learner actions go through a same-origin frontend API bridge. The backend scopes reads and writes to the cookie-resolved learner. Private sources remain outside the public seed contract. Plan revisions, pause and resume, partial outcomes, model-driven observations, voice, and dynamically generated visuals remain in their later checkpoints.

Verification passed for four backend tests, Alembic schema drift and seed checks, frontend lint, production build and type checking, and a keyless Docker Compose smoke test through the same-origin frontend API. The smoke test covered a grounded answer, a source gap, visitor isolation, completion, journal save, and carrying a focus into a fresh attempt. The backend integration test also reopens persisted history after creating a new app instance and reseeding.

### B3 provider review

The archive used native speech with sideband updates. OpenAI documents that a sideband context acknowledgment does not confirm silence or prove which speech was played. GPT-Live can paraphrase committed commentary and may speak independently. Acknowledgment suppression alone therefore cannot enforce the commit boundary. The live spike should correlate the delegation, committed step/version, and browser playback, and verify an application-controlled playback gate for turns where premature audio would be misleading. Keep native interruption and low-risk acknowledgments where testing shows they work. Live provider verification remains open and was not needed for the deterministic workflow. [OpenAI delegation guide](https://developers.openai.com/api/docs/guides/live-delegation)

### Checkpoint 3 — Practice state

Practice supports preparation, explicit ordered completion, pause and resume, early finish with an optional outcome note, and abandonment. Early finish keeps unfinished steps incomplete and permits a journal. Abandonment remains a separate outcome. Browsing and historical review do not issue a progress command.

A plan revision keeps the completed prefix intact. The API accepts a replacement list of pending steps and the UI edits one pending step at a time. The prior plan and completion count are saved with the reason in the same transaction as the new plan. Existing source references remain on unchanged steps. Learner-edited instructions are labelled as adaptations, and their previous source references are removed from the new revision. Existing attempts keep their own plan when workshop seed data changes.

This slice keeps the ordered progress cursor and atomic version check from Checkpoint 2. Repeating a state-changing request with an old version returns a conflict and leaves progress unchanged. A command receipt table and independent per-step repeat or skip executions are deferred until a workflow needs those semantics. The current UI supports revisiting a step for review.

Both expanded seeds validated. Verification passed for five backend tests, frontend lint, build and type checks, migration on the existing Docker volume, and Alembic schema drift. The Compose smoke test used the expanded origami fixture and checked pause and resume, revision history, duplicate command rejection, and an early finish with a saved journal.

### Checkpoint 4 — Voice and guidance cards

Both pipelines are implemented behind `VOICE_PIPELINE`. B4 sends browser PCM to Saaras, settles turns with provider VAD, runs Luna, and streams Bulbul audio. It warms synthesis while reasoning runs and cancels current synthesis on a new speech boundary. B3 keeps browser media on GPT-Live WebRTC and uses a server-side connection for client delegation, transcript collection, and commentary. It suppresses delegation acknowledgments, commits changes through practice services, and opens the browser gain gate after a subsequent provider output transcript. Audio is gated again on interruption, mute, or timeout. Native output timing and alignment with an actual live provider remain acceptance checks. The output transcript is a timing signal and does not prove which WebRTC samples played. [OpenAI delegation guide](https://developers.openai.com/api/docs/guides/live-delegation)

The frontend exposes separate voice recall and practice sessions in the corresponding workshop context. The existing text and touch controls remain available. Both pipelines share the same version checks and persisted state transitions. The coach selects exact attributable passages, rejects obsolete commands, and records only observations that correspond to a phrase in the learner's input. Diagrams run asynchronously, use the static SVG allowlist and one bounded formatting repair, and are retained for the appropriate step content. Production diagnostics use operational metadata without storing raw audio or transcripts. The local inspector shows prompt bundles with content hashes, individual Luna invocations, and application outcomes as separate views. The development Compose override mounts prompt files for editing without a rebuild.

The voice controls and automated tests use the configured provider contracts. The Docker stack defaults to keyless text and touch mode. Live testing still requires configured OpenAI access, plus Sarvam access for B4, to verify native audio alignment, language following, and provider latency.

Verification passed for ten backend tests, frontend lint, production build and type checking, and the migration on the existing Compose volume. Fake provider sockets exercised B3 delegation and commentary, B4 synthesis and interruption, practice-state commits, SVG retrieval and learner isolation. The real keyless Compose stack passed authenticated same-origin WebSocket upgrade, unauthorized upgrade rejection, worklet delivery, and the practice regression.

### Conversational B4 refinements with shared B3 support

The application supplies Luna with the committed current and upcoming steps, completed work, saved constraints, improvement focus, relevant observations, reviewed step context, and recent dialogue. B4 carries forward a short buffer of interrupted, unhandled transcript fragments. After an accepted turn, its fragments are retired so they cannot drive a repeated command. B3 retains its native WebRTC transport and uses the same coaching and recall logic.

An explicit advance can update the plan. A preview question leaves progress unchanged. Explicitly requested same-activity adaptations revise pending steps through the existing optimistic version check and preserve completed work. A model-written spoken cue for a change is used when its target matches the committed step. A concise fallback covers missing or mismatched cues. Useful evidence and longer guidance belong on the card.

When an OpenAI key is configured, typed and spoken recall share a workshop-scoped reasoning path. The app checks each excerpt against the provided source item before presenting it as evidence and saves the conversational answer alongside citations. General advice has its own field and label. Keyless typed recall retains the deterministic extractive fallback. Existing recall history remains readable.

### Practice workspace and voice closure

The learner viewport now presents preparation, guided execution, reflection, journal review, closure, and the completed overview as distinct screen states. The execution body scrolls independently of its persistent step and voice controls. Browsing changes the viewed card only. The tablet step card places a cached or generated visual alongside instruction when available. Provider and prompt diagnostics appear in the optional desktop inspector outside the learner viewport.

Physical completion or early finish opens reflection without tearing down the live connection. Reflection responses and optional postponed drafts are stored separately from the saved journal. Reviewed journal fields are saved through an explicit touch or voice action. A close request with an unsaved draft asks what to do with it. After journal handling, the coach can answer another question and offer to close again.

B3 and B4 share these actions and the versioned wrap-up state. On confirmed closure, the browser stops microphone tracks before the farewell drains. B4 uses the scheduled audio completion signal and B3 uses a browser audio silence estimate with a bounded timeout. A direct stop-listening request bypasses the farewell and preserves the current learning state. Closing a conversation does not restart or erase execution.

### Checkpoint 5 — Reflection and return

A repeat attempt starts at step one with the latest actionable journal entry for the same learner, workshop, and activity. It takes the saved improvement focus or falls back to the recorded difficulty. The learner can keep, edit, or clear that suggestion. The application picks a single step based on overlap between the focus and the saved instructions. If there is no match, it uses the preparation of the first step to establish what to watch for. The step card adds a check, and the shared coaching prompt asks for one relevant check or experiment at that step. The saved workshop instructions and progress rules still govern completion.

Recall exchanges store an optional parent exchange ID. The learner can continue from a saved question in text or voice, and a fresh question opens a new branch. Each reasoned follow-up receives up to five ancestors from that learner and workshop. Citations still come from independently validated source passages. Keyless recall uses the prior topic only to rank otherwise matching excerpts.

The learner screen requests a diagram when it displays a practice step, independently of the microphone. A shared, bounded background worker serves both HTTP and voice requests, deduplicates in-flight work, and schedules one upcoming diagram after the displayed current step settles. Valid diagrams persist against the step fingerprint and workers discard superseded revisions. The development inspector displays the current diagram state. Background generation logs timings and outcomes without recording the SVG.

Verification passed for the backend suite, upgrade and schema comparison, frontend lint, build and type checks, and Docker Compose with and without credentials. The mobile browser check exercised a persisted follow-up, diagram loading and browsing with mocked SVG responses, and saving a difficulty that adds a check to a repeat attempt. Live voice quality and diagram clarity remain release checks.

### Learner navigation and visual system

Home and Library are the active global destinations. Standalone Practice, Journal, Profile, and Settings remain disabled. The workshop-specific paths still lead to practice, journals, and repeat attempts. Home uses the existing learner-scoped history and the latest available saved journal per workshop.

Phone layouts use the floating navigation, while tablet layouts use a sidebar. Practice and focused voice recall use the full learner viewport. Local Compose defaults to a preview workspace with persistent device controls and a session inspector outside the learner viewport. A single app tree runs at the exact device preset dimensions. Switching presets changes its container dimensions and scale. Standalone mode renders the learner app directly. Prompt traces and observations are available only under development inspection.

The mobile tab bar uses the MIT-licensed Liquid Glass surface with application-owned links and disabled controls. Its browser fallback uses frosting or a solid fill. A lighter glass surface keeps live voice controls separate from the optical filter. Practice instructions and journals stay on solid surfaces. [Liquid Glass documentation](https://liquidglass.theatom.lk/docs)

### B3 reply delivery

Luna can begin on the settled transcript while B3 waits briefly for the corresponding delegation. Replies use the matched client delegation when it arrives in time. A missing delegation is logged before sending general commentary. A reasoning failure can produce a brief spoken retry message while preserving practice state.

B3 plays the remote WebRTC track through a browser audio element. The application unmutes it after a matching commentary acknowledgment or a provider output transcript for an armed reply. Receiver audio energy provides the browser-side onset and drain estimates. Logs correlate Luna's outcome, commentary, the playback signal, the browser player, and inbound audio without recording transcripts or audio.
