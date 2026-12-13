"use client";

/* eslint-disable @next/next/no-img-element */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AudioLines, Mic, MicOff, PhoneOff } from "lucide-react";
import type { Exchange, WrapDetail } from "../workshops/learning-client";
import { Button } from "../../components/button";
import { GlassSurface } from "../../components/glass-surface";
import { SourceEvidence, type Citation } from "../recall/source-evidence";
import { useStepDiagram } from "../practice/step-diagram";
import type { TimerSnapshot } from "../practice/practice-timer";
import { VoiceDiagnostics, type DiagnosticEvent } from "./voice-diagnostics";
import { canSpeak, clearNativeReply, connectPeer, dispose, stopOutput, type Connection } from "./connection";

export type VoiceStatus = { pipeline: string; unavailable: string | null; inspect: boolean };
type Step = { id: string; title: string };
type Card = {
  title: string;
  text: string;
  mode?: string | null;
  citation?: Citation | null;
  citations?: Citation[];
  supplementary?: string;
};
type Trace = { stage: string; operation: string; trace: string };
export type VoiceDisplay = {
  replyButton: ReactNode;
  voiceNotice: string;
  controls: ReactNode;
  visual: ReactNode;
  coach: ReactNode;
  transcript: ReactNode;
  status: string;
};

export function Voice<P extends { version: number }>(
  { availability, workshopId, practiceId, planRevision, step, activeStepId, onPractice, onSessionEnd, onWrap, onReconnect,
    recallParent, onRecall, renderWorkspace, stateVersion, wrapVersion, disconnect, observations,
    timerRevision, onTimer, startLabel = "Start voice" }: {
    availability: VoiceStatus;
    workshopId: string;
    practiceId?: string;
    planRevision?: number;
    step?: Step;
    activeStepId?: string;
    recallParent?: string;
    onRecall?: (exchange: Exchange) => void;
    onPractice?: (practice: P) => void;
    onSessionEnd?: () => void;
    onReconnect?: () => Promise<void>;
    onWrap?: (detail: WrapDetail) => void;
    renderWorkspace?: (display: VoiceDisplay) => ReactNode;
    stateVersion?: number;
    wrapVersion?: number;
    disconnect?: number;
    observations?: WrapDetail["observations"];
    startLabel?: string;
    timerRevision?: number;
    onTimer?: (timer: TimerSnapshot) => void;
  },
) {
  const connection = useRef<Connection | null>(null);
  const callback = useRef(onPractice);
  const onWrapRef = useRef(onWrap);
  const onTimerRef = useRef(onTimer);
  const finishRef = useRef<((session: Connection) => void) | null>(null);
  const [status, setStatus] = useState("idle");
  const [muted, setMuted] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [transcript, setTranscript] = useState<{
    role: string; text: string; utteranceId?: number; replyId?: string; spoken?: string;
    liveEntryId?: number; interrupted?: boolean;
  }[]>([]);
  const [ended, setEnded] = useState(false);
  const [reconnect, setReconnect] = useState(false);
  const [caption, setCaption] = useState("");
  const [card, setCard] = useState<Card | null>(null);
  const diagram = useStepDiagram(practiceId, step?.id, planRevision, activeStepId);
  const [notice, setNotice] = useState("");
  const [latency, setLatency] = useState<number | null>(null);
  const [nativePlayback, setNativePlayback] = useState("");
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [inspect, setInspect] = useState(false);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [diagnostics, setDiagnostics] = useState<DiagnosticEvent[]>([]);
  const [startupTrace, setStartupTrace] = useState<Record<string, number | string> | null>(null);
  const [traceStage, setTraceStage] = useState("composition");
  useEffect(() => {
    callback.current = onPractice;
    onWrapRef.current = onWrap;
    onTimerRef.current = onTimer;
  }, [onPractice, onWrap, onTimer]);
  useEffect(() => {
    const session = connection.current;
    if (disconnect && session) finishRef.current?.(session);
  }, [disconnect]);
  useEffect(() => {
    const socket = connection.current?.socket;
    if (practiceId && status === "listening" && socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "sync", step_id: step?.id ?? null, plan_revision: planRevision }));
    }
  }, [planRevision, practiceId, status, stateVersion, step?.id, wrapVersion]);
  useEffect(() => {
    const socket = connection.current?.socket;
    if (timerRevision !== undefined && status === "listening" && socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "timer_sync" }));
    }
  }, [status, timerRevision]);
  useEffect(() => {
    const cleanup = () => {
      if (connection.current) finishRef.current?.(connection.current);
    };
    window.addEventListener("pagehide", cleanup);
    return () => {
      window.removeEventListener("pagehide", cleanup);
      if (connection.current) dispose(connection.current);
    };
  }, []);

  const visible = diagram.state?.visual;

  function finish(session: Connection) {
    if (session.closed) return;
    dispose(session);
    if (connection.current === session) connection.current = null;
    setStatus("idle");
    setMuted(false);
    setSpeaking(false);
    setThinking(false);
    setEnded(true);
    onSessionEnd?.();
  }

  useEffect(() => { finishRef.current = finish; });

  function playbackDone(session: Connection) {
    if (!session.closing || !session.farewellReady || session.drainSent || session.closed) return;
    if (session.socket?.readyState === WebSocket.OPEN) {
      session.drainSent = true;
      session.socket.send(JSON.stringify({ type: "playback_done" }));
    } else finish(session);
  }

  async function start() {
    if (connection.current || availability.unavailable) return;
    const startedAt = performance.now();
    const connectionId = crypto.randomUUID();
    const setup: Record<string, number | string> = { mic_permission: "unknown" };
    const browserTime = () => Math.round(performance.now() - startedAt);
    const markSetup = (key: string) => { setup[key] ??= browserTime(); };
    const session: Connection = { closed: false, generation: 0 };
    connection.current = session;
    setStatus("connecting");
    setEnded(false);
    setTranscript([]);
    setThinking(false);
    setNotice("");
    setCaption("");
    setCard(null);
    setLatency(null);
    setNativePlayback("");
    setAudioBlocked(false);
    setTraces([]);
    setDiagnostics([]);
    setStartupTrace(null);
    const saveStartup = () => {
      if (inspect && availability.inspect) setStartupTrace({ connection: connectionId, ...setup });
    };
    try {
      if (reconnect) {
        await onReconnect?.();
        markSetup("reconnect_loaded_ms");
      }
      if (session.closed) return;
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Microphone access requires localhost or HTTPS.");
      session.liveRecall = !practiceId;
      void navigator.permissions?.query({ name: "microphone" })
        .then(({ state }) => { setup.mic_permission = state; })
        .catch(() => {});
      markSetup("mic_requested_ms");
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
      if (session.closed) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      markSetup("mic_ms");
      session.stream = stream;
      stream.getAudioTracks().forEach((track) => { track.enabled = false; });
      const query = new URLSearchParams({ connection: connectionId, workshop: workshopId, ...(practiceId ? { practice: practiceId } : {}), inspect: inspect ? "1" : "0" });
      if (recallParent) query.set("parent", recallParent);
      if (!reconnect && practiceId && step && planRevision != null) {
        query.set("viewed_step", step.id);
        query.set("plan_revision", String(planRevision));
      }
      const protocol = location.protocol === "https:" ? "wss:" : "ws:";
      const socket = new WebSocket(`${protocol}//${location.host}/api/voice/socket?${query}`);
      session.socket = socket;
      session.startTimer = setTimeout(() => {
        saveStartup();
        setNotice("Voice could not connect. Start again to retry.");
        finish(session);
      }, 25000);
      function startCapture() {
        if (session.closed || session.captureStarted || !session.backendReady) return;
        if (session.peer?.connectionState !== "connected") return;
        session.captureStarted = true;
        clearTimeout(session.startTimer);
        stream.getAudioTracks().forEach((track) => { track.enabled = true; });
        setStatus("listening");
        setReconnect(false);
        markSetup("capture_ms");
        socket.send(JSON.stringify({ type: "native_capture_ready", ...setup }));
        saveStartup();
      }
      socket.onclose = (event) => {
        if (session.closed) return;
        console.info("AfterClass voice socket closed", {
          connectionId, code: event.code, clean: event.wasClean, elapsedMs: Math.round(performance.now() - startedAt),
          stage: session.captureStarted ? "listening" : "connecting",
        });
        saveStartup();
        if (!session.closing) {
          setReconnect(true);
          if (event.code === 4001) setNotice("This voice connection reached its time limit. Reconnect to continue.");
          else setNotice((message) => message || "Voice disconnected. Reconnect to continue.");
        }
        finish(session);
      };
      socket.onmessage = async ({ data }) => {
        if (session.closed) return;
        try {
          const event = JSON.parse(data);
          switch (event.type) {
            case "ready":
              markSetup("sideband_ms");
              session.backendReady = true;
              startCapture();
              break;
            case "answer":
              markSetup("answer_received_ms");
              if (session.peer) {
                await session.peer.setRemoteDescription({ type: "answer", sdp: event.sdp });
                markSetup("answer_ms");
              }
              break;
            case "caption": {
              setCaption(event.final ? "" : event.text);
              if (event.final) {
                const utteranceId = typeof event.utterance_id === "number" ? event.utterance_id : undefined;
                setTranscript((items) => {
                  const entry = { role: "You", text: event.text, utteranceId };
                  if (utteranceId !== undefined && items.some((item) => item.utteranceId === utteranceId)) {
                    return items.map((item) => item.utteranceId === utteranceId ? entry : item);
                  }
                  return [...items, entry];
                });
              }
              break;
            }
            case "audio_stop":
              session.generation = event.generation;
              session.speechEnd = undefined;
              session.firstAudio = undefined;
              if (practiceId && socket.readyState === WebSocket.OPEN) {
                const replyId = session.nativeReplyId;
                if (replyId && !session.nativeReplyQuiet) {
                  setTranscript((items) => items.map((item) => item.replyId === replyId
                    ? { ...item, interrupted: true } : item));
                }
                clearNativeReply(session);
                socket.send(JSON.stringify({
                  type: "native_output_reset", generation: session.generation,
                  player_muted: session.nativeOutput?.muted, track_present: !!session.nativeReceiver,
                }));
              }
              setSpeaking(false);
              setThinking(false);
              break;
            case "speech_end":
              setThinking(true);
              session.speechEnd = performance.now();
              session.firstAudio = undefined;
              break;
            case "practice":
              setCard(null);
              callback.current?.(event.practice as P);
              break;
            case "wrap":
              onWrapRef.current?.(event as WrapDetail);
              break;
            case "practice_timer":
              onTimerRef.current?.(event.timer as TimerSnapshot);
              break;
            case "closing":
              session.closing = true;
              session.stream?.getTracks().forEach((track) => track.stop());
              setStatus("closing");
              setThinking(false);
              setCard({ title: "Practice coach", text: event.text });
              session.drainTimer = setTimeout(() => finish(session), 16000);
              break;
            case "farewell_end":
              session.farewellReady = true;
              if (session.nativeReplyQuiet) playbackDone(session);
              break;
            case "ended":
              finish(session);
              break;
            case "settled":
              setThinking(false);
              break;
            case "guidance":
              if (canSpeak(session, event.generation)) {
                setThinking(false);
                setCard(event);
                if (practiceId && typeof event.generation === "number" && socket.readyState === WebSocket.OPEN) {
                  socket.send(JSON.stringify({ type: "native_guidance_received", generation: event.generation }));
                }
              }
              break;
            case "visual":
              if (event.practice_id === practiceId) diagram.receive(event);
              break;
            case "recall":
              onRecall?.(event.exchange);
              break;
            case "live_recall_delta":
              if (session.liveRecall && typeof event.entry_id === "number" && typeof event.delta === "string") {
                setTranscript((items) => {
                  const last = items.at(-1);
                  if (last && last.liveEntryId === event.entry_id) {
                    return [...items.slice(0, -1), { ...last, text: last.text + event.delta }];
                  }
                  return [...items, { role: event.role, text: event.delta, liveEntryId: event.entry_id }];
                });
              }
              break;
            case "native_transcript":
              if (session.nativeReplyId === event.reply_id && typeof event.delta === "string") {
                const delta: string = event.delta;
                setTranscript((items) => items.map((item) => item.replyId === event.reply_id
                  ? { ...item, spoken: (item.spoken ?? "") + delta } : item));
              }
              break;
            case "live_practice_delta":
              if (practiceId && typeof event.entry_id === "number" && typeof event.delta === "string") {
                setTranscript((items) => {
                  const previous = items.find((item) => item.liveEntryId === event.entry_id);
                  return previous
                    ? items.map((item) => item === previous ? { ...item, text: item.text + event.delta } : item)
                    : [...items, { role: "Coach", text: event.delta, liveEntryId: event.entry_id }];
                });
              }
              break;
            case "native_audio":
              if (canSpeak(session, event.generation) && typeof event.reply_id === "string") {
                const replyId = event.reply_id;
                if (typeof event.text === "string" && event.text) {
                  setTranscript((items) => [...items, { role: "Coach", text: event.text, replyId }]);
                }
                const output = session.nativeOutput;
                const receiver = session.nativeReceiver;
                clearNativeReply(session);
                session.nativeReplyId = replyId;
                const isCurrent = () => canSpeak(session, event.generation) && session.nativeReplyId === replyId;
                const report = (stage: string, label: string) => {
                  setNativePlayback(label);
                  if (socket.readyState === WebSocket.OPEN) {
                    socket.send(JSON.stringify({ type: "native_playback", stage, reply_id: replyId, browser_ms: browserTime() }));
                  }
                };
                if (!output?.srcObject || !receiver) {
                  report("gate_unavailable", "Remote audio track is unavailable");
                  break;
                }
                if (!output.paused && !output.muted) report("media_playing", "Player open");

                const armedAt = performance.now();
                let lastAudio: number | undefined;
                let quietReported = false;
                let reading = false;
                let statsError = false;
                let receivePeak: number | undefined;
                let checkpoints = 0;
                let previousEnergy: number | undefined;
                let previousDuration: number | undefined;
                type Counters = { packets: number; bytes: number; samples?: number; receive_energy?: number };
                let baseline: Counters | undefined;
                let latest: Counters | undefined;
                const delta = (value?: number, initial?: number) =>
                  value === undefined || initial === undefined ? undefined : value - initial;
                session.nativeMonitor = setInterval(async () => {
                  if (!isCurrent() || output.paused || output.muted) return;
                  const now = performance.now();
                  if (checkpoints < 2 && now - armedAt >= (checkpoints === 0 ? 2000 : 5500)) {
                    checkpoints += 1;
                    if (socket.readyState === WebSocket.OPEN) {
                      socket.send(JSON.stringify({
                        type: "native_audio_diagnostics", reply_id: replyId, checkpoint: checkpoints,
                        inbound_stats: !!baseline, stats_error: statsError, track_muted: receiver.track.muted,
                        player_playing: !output.paused && !output.muted,
                        packets: delta(latest?.packets, baseline?.packets),
                        bytes: delta(latest?.bytes, baseline?.bytes),
                        samples: delta(latest?.samples, baseline?.samples),
                        receive_energy: delta(latest?.receive_energy, baseline?.receive_energy),
                        receive_peak: receivePeak,
                      }));
                    }
                  }
                  setSpeaking(lastAudio !== undefined && now - lastAudio < 400);
                  if (lastAudio !== undefined && now - lastAudio > 1100) {
                    session.nativeReplyQuiet = true;
                    if (!quietReported && socket.readyState === WebSocket.OPEN) {
                      quietReported = true;
                      socket.send(JSON.stringify({ type: "native_playback", stage: "speech_signal_quiet", reply_id: replyId, browser_ms: browserTime() }));
                    }
                    playbackDone(session);
                  }
                  if (reading) return;
                  reading = true;
                  try {
                    const stats = await receiver.getStats();
                    if (!isCurrent() || output.muted || output.paused) return;
                    for (const inbound of stats.values()) {
                      if (inbound.type !== "inbound-rtp" || (inbound.kind ?? inbound.mediaType) === "video") continue;
                      latest = {
                        packets: inbound.packetsReceived, bytes: inbound.bytesReceived,
                        samples: inbound.totalSamplesReceived, receive_energy: inbound.totalAudioEnergy,
                      };
                      baseline ??= latest;
                      if (typeof inbound.audioLevel === "number") {
                        receivePeak = Math.max(receivePeak ?? 0, inbound.audioLevel);
                      }
                      const energy = delta(latest.receive_energy, previousEnergy) ?? 0;
                      const duration = delta(inbound.totalSamplesDuration, previousDuration) ?? 0;
                      previousEnergy = latest.receive_energy;
                      previousDuration = inbound.totalSamplesDuration;
                      if (inbound.audioLevel > 0.008 || (duration > 0 && energy / duration > 0.000064)) {
                        if (lastAudio === undefined) {
                          report("first_audio", "Speech signal received");
                          if (session.speechEnd != null && session.firstAudio == null) {
                            session.firstAudio = now;
                            setLatency(Math.round(now - session.speechEnd));
                          }
                        }
                        lastAudio = now;
                        session.nativeReplyQuiet = false;
                      }
                    }
                  } catch {
                    if (isCurrent()) statsError = true;
                  } finally {
                    reading = false;
                  }
                }, 100);
                session.nativeTimer = setTimeout(() => {
                  if (!isCurrent() || lastAudio !== undefined) return;
                  report("audio_timeout", "No speech signal detected");
                  setSpeaking(false);
                }, 6000);
              }
              break;
            case "voice_diagnostics":
              if (inspect && availability.inspect && Array.isArray(event.events)) {
                setDiagnostics((items) => [...items, ...event.events].slice(-4000));
              }
              break;
            case "inspect":
              setTraces((items) => [...items.slice(-29), event]);
              break;
            case "relay_expiring":
              setNotice("This voice connection is nearing its time limit. Your saved progress will carry over when you reconnect.");
              break;
            case "notice":
              setThinking(false);
              setNotice(event.detail);
              break;
          }
        } catch {
          setNotice("Voice received an invalid event. Start voice again to retry.");
          finish(session);
        }
      };

      socket.onopen = () => {
        markSetup("socket_open_ms");
        void connectPeer(session, stream, {
          onMark: markSetup,
          onIceResult: (result) => { setup.ice_result = result; },
          onConnected: () => {
            markSetup("media_ms");
            startCapture();
          },
          onOffer: (sdp) => {
            markSetup("offer_ms");
            socket.send(JSON.stringify({ type: "offer", sdp }));
          },
          onAudioBlocked: () => setAudioBlocked(true),
          onFailed: () => {
            saveStartup();
            console.info("AfterClass WebRTC failed", { connectionId, state: session.peer?.connectionState });
            setReconnect(true);
            setNotice("Audio connection failed. Reconnect to continue.");
            finish(session);
          },
        });
      };
    } catch (error) {
      if (!session.closed) {
        saveStartup();
        setNotice(error instanceof Error ? error.message : "Could not start the microphone.");
        finish(session);
      }
    }
  }

  async function enableNativeAudio() {
    const session = connection.current;
    const output = session?.nativeOutput;
    if (!session || !output?.srcObject) return;
    try {
      await output.play();
      if (!session.closed) {
        setAudioBlocked(false);
        setNotice("");
      }
    } catch {
      if (!session.closed) setNotice("Audio playback is blocked. Check this site’s autoplay settings.");
    }
  }

  function toggleMute() {
    const session = connection.current;
    if (!session || status !== "listening") return;
    const next = !muted;
    session.stream?.getAudioTracks().forEach((track) => { track.enabled = !next; });
    if (next && session.liveRecall) {
      stopOutput(session);
      setSpeaking(false);
    }
    if (session.liveRecall && session.nativeOutput) session.nativeOutput.muted = next;
    if (session.channel?.readyState === "open") {
      session.channel.send(JSON.stringify({ type: next ? "session.input_audio.mute" : "session.input_audio.unmute" }));
    }
    session.socket?.send(JSON.stringify({ type: "mute", muted: next }));
    setMuted(next);
  }

  function disconnectVoice() {
    const session = connection.current;
    if (!session) return;
    if (!session.liveRecall || session.socket?.readyState !== WebSocket.OPEN || !session.captureStarted) {
      finish(session);
      return;
    }
    if (session.closing) return;
    session.closing = true;
    session.stream?.getTracks().forEach((track) => track.stop());
    stopOutput(session);
    setStatus("closing");
    session.socket.send(JSON.stringify({ type: "end" }));
    session.drainTimer = setTimeout(() => finish(session), 2000);
  }

  const stateLabel = status === "closing" ? "Ending voice session"
    : status === "idle" ? ended ? "Voice session ended · microphone disconnected" : "Microphone disconnected"
    : status === "connecting" ? "Connecting · wait for Listening" : muted ? "Muted" : speaking ? "Coach speaking" : thinking ? "Thinking" : "Listening";
  const voiceMode = status === "listening" ? muted ? "muted" : speaking ? "speaking" : thinking ? "thinking" : "listening" : status;
  const replyButton = !availability.unavailable && (
    <Button type="button" className="voice-start" onClick={() => void start()}>
      <Mic aria-hidden="true" />Reply by voice
    </Button>
  );
  const controls = <GlassSurface className="voice-controls">
    <span className="voice-indicator" data-state={voiceMode}>
      {voiceMode === "listening" || voiceMode === "thinking" || voiceMode === "speaking" ? (
        <span className="voice-wave" aria-hidden="true">
          {[8, 16, 24, 14, 28, 20, 12, 22, 10].map((height, index) =>
            <span key={index} style={{ height, animationDelay: `-${index * 115}ms` }} />
          )}
        </span>
      ) : (
        <span className="voice-orb" aria-hidden="true">
          {muted || status === "idle" ? <MicOff /> : <Mic />}
        </span>
      )}
      <span role="status">{stateLabel}</span>
    </span>
    <div className="voice-actions">
      {status === "idle"
        ? <Button variant="primary" type="button" disabled={!!availability.unavailable} onClick={() => void start()}>
            {practiceId && <AudioLines aria-hidden="true" />}
            {reconnect ? "Reconnect voice" : startLabel}
          </Button>
        : <>
          {audioBlocked && <Button type="button" onClick={() => void enableNativeAudio()}>Play audio</Button>}
          <Button type="button" aria-label={muted ? "Unmute microphone" : "Mute microphone"} aria-pressed={muted}
            title={muted ? "Unmute microphone" : "Mute microphone"} className="voice-icon-button"
            disabled={status !== "listening"} onClick={toggleMute}>{muted ? <Mic aria-hidden="true" /> : <MicOff aria-hidden="true" />}</Button>
          <Button type="button" aria-label="Disconnect voice" title="Disconnect voice" className="voice-icon-button voice-disconnect"
            onClick={disconnectVoice}><PhoneOff aria-hidden="true" /></Button>
        </>}
    </div>
    {availability.unavailable && <p className="source-label voice-control-note">Voice is unavailable right now.</p>}
    {notice && <p role="status" className="voice-control-note">{notice}</p>}
  </GlassSurface>;
  const coach = card && <article className="coach-message">
    <p><strong>Coach</strong> <span aria-hidden="true">·</span> {card.text}</p>
    {card.supplementary && <p><strong>General advice</strong> {card.supplementary}</p>}
    <SourceEvidence citations={card.citations ?? (card.citation ? [card.citation] : [])} />
  </article>;
  const visual = visible ? <figure className="voice-visual">
    <img alt={visible.alt} src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(visible.svg)}`} />
    <figcaption>{visible.alt}</figcaption>
  </figure> : !step || diagram.state?.status === "disabled" || diagram.state?.status === "stale" ? null
    : diagram.state?.status === "unavailable" ? <div className="diagram-status">
      <p role="status">Diagram unavailable</p>
      <Button type="button" variant="quiet" onClick={diagram.retry}>Retry diagram</Button>
    </div> : <p className="diagram-status" role="status">Preparing diagram…</p>;
  const conversation = (transcript.length > 0 || caption) && <details className="practice-transcript">
    <summary>Conversation</summary>
    <div className="transcript-list">
      {transcript.map((entry, index) => <p key={entry.replyId ?? index} data-role={entry.role}>
        <strong>{entry.replyId ? entry.spoken?.trim() ? "Coach audio transcript" : "Coach reply"
          : entry.liveEntryId !== undefined && practiceId ? "Coach live transcript" : entry.role}</strong>{" "}
        {entry.spoken?.trim() || entry.text}{entry.interrupted && entry.spoken?.trim() ? " (interrupted)" : ""}
      </p>)}
      {caption && <p data-role="You"><strong>You</strong> {caption}</p>}
    </div>
  </details>;

  const inspectorTarget = typeof document !== "undefined" ? document.getElementById("developer-inspector") : null;
  const inspector = inspectorTarget && createPortal(
    <details className="voice-inspector" open>
      <summary>Session details</summary>
      <dl><dt>Voice pipeline</dt><dd>{availability.pipeline === "b3" ? "B3 · GPT-Live" : "Off"}</dd>
        <dt>Conversation state</dt><dd>{stateLabel}</dd>
        {stateVersion != null && <><dt>Practice version</dt><dd>{stateVersion}</dd></>}
        {step && <><dt>Step diagram</dt><dd>{step.title} · {diagram.state?.status ?? "pending"}</dd></>}
        {latency != null && <><dt>Turn to browser audio</dt><dd>{latency} ms</dd></>}
        {nativePlayback && <><dt>B3 playback</dt><dd>{nativePlayback}</dd></>}
      </dl>
      {availability.unavailable && <p className="source-label">{availability.unavailable}</p>}
      {availability.inspect && observations && observations.length > 0 && <details><summary>Observations</summary>
        <ul>{observations.map(({ text }, index) => <li key={index}>{text}</li>)}</ul></details>}
      {availability.inspect && <label><input type="checkbox" disabled={status !== "idle"} checked={inspect} onChange={(event) => setInspect(event.target.checked)} /> Inspect the next session</label>}
      {availability.inspect && <VoiceDiagnostics startup={startupTrace} events={diagnostics} />}
      {availability.inspect && traces.length > 0 && <>
        <label>Trace <select value={traceStage} onChange={(event) => setTraceStage(event.target.value)}>
          <option value="composition">Prompt composition</option>
          <option value="invocation">Provider invocations</option>
          <option value="orchestration">Application chain</option>
        </select></label>
        {traces.filter((trace) => trace.stage === traceStage).map((trace, index) => (
          <details key={`${trace.trace}:${index}`}><summary>{trace.operation} · {trace.trace.slice(0, 8)}</summary>
            <pre className="voice-trace">{JSON.stringify(trace, null, 2)}</pre>
          </details>
        ))}
      </>}
    </details>, inspectorTarget,
  );

  return <>{inspector}{renderWorkspace
    ? renderWorkspace({ replyButton, voiceNotice: notice, controls, visual, coach, transcript: conversation, status })
    : <section className="surface flow-panel voice-panel" aria-label="Voice recall">
        {controls}{coach}{conversation}
      </section>}</>;
}
