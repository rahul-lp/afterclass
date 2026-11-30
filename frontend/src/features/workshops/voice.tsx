"use client";

/* eslint-disable @next/next/no-img-element */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AudioLines, Mic, MicOff, Square } from "lucide-react";
import type { Exchange, WrapDetail } from "./learning-client";
import { Button } from "../../components/button";
import { GlassSurface } from "../../components/glass-surface";
import { SourceEvidence, type Citation } from "./source-evidence";
import { useStepDiagram } from "./step-diagram";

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
type Connection = {
  closed: boolean;
  socket?: WebSocket;
  peer?: RTCPeerConnection;
  channel?: RTCDataChannel;
  stream?: MediaStream;
  nativeOutput?: HTMLAudioElement;
  nativeReplyId?: string;
  nativeReplyQuiet?: boolean;
  nativeReceiver?: RTCRtpReceiver;
  nativeMonitor?: ReturnType<typeof setInterval>;
  context?: AudioContext;
  worklet?: AudioWorkletNode;
  scheduled: Set<AudioBufferSourceNode>;
  playAt: number;
  generation: number;
  nativeTimer?: ReturnType<typeof setTimeout>;
  startTimer?: ReturnType<typeof setTimeout>;
  speechEnd?: number;
  firstAudio?: number;
  closing?: boolean;
  farewellReady?: boolean;
  native?: boolean;
  liveRecall?: boolean;
  backendReady?: boolean;
  captureStarted?: boolean;
  drainSent?: boolean;
  drainTimer?: ReturnType<typeof setTimeout>;
};

function clearNativeReply(session: Connection) {
  session.nativeReplyId = undefined;
  session.nativeReplyQuiet = false;
  clearTimeout(session.nativeTimer);
  clearInterval(session.nativeMonitor);
}

function stopOutput(session: Connection) {
  for (const node of session.scheduled) node.stop();
  session.scheduled.clear();
  session.playAt = 0;
  clearNativeReply(session);
  if (session.nativeOutput) session.nativeOutput.muted = true;
}

function dispose(session: Connection) {
  session.closed = true;
  clearTimeout(session.startTimer);
  clearTimeout(session.drainTimer);
  stopOutput(session);
  if (session.socket?.readyState === WebSocket.OPEN) session.socket.send(JSON.stringify({ type: "end" }));
  session.socket?.close();
  if (session.channel?.readyState === "open") session.channel.send(JSON.stringify({ type: "session.close" }));
  session.channel?.close();
  session.peer?.close();
  session.stream?.getTracks().forEach((track) => track.stop());
  if (session.nativeOutput) {
    session.nativeOutput.pause();
    session.nativeOutput.srcObject = null;
    session.nativeOutput.remove();
  }
  session.worklet?.disconnect();
  void session.context?.close();
}

async function gatherIce(peer: RTCPeerConnection) {
  if (peer.iceGatheringState === "complete") return;
  await new Promise<void>((resolve) => {
    const stop = () => {
      clearTimeout(timer);
      peer.removeEventListener("icegatheringstatechange", check);
      resolve();
    };
    const check = () => { if (peer.iceGatheringState === "complete") stop(); };
    const timer = setTimeout(stop, 2500);
    peer.addEventListener("icegatheringstatechange", check);
  });
}

function playChunk(session: Connection, encoded: string, playbackFinished: () => void) {
  const context = session.context;
  if (!context) return;
  const binary = atob(encoded);
  const length = Math.floor(binary.length / 2);
  if (!length || length > 240000) return;
  const data = context.createBuffer(1, length, 24000);
  const samples = data.getChannelData(0);
  for (let index = 0; index < length; index++) {
    const pcm = binary.charCodeAt(index * 2) | (binary.charCodeAt(index * 2 + 1) << 8);
    samples[index] = (pcm >= 32768 ? pcm - 65536 : pcm) / 32768;
  }
  const node = context.createBufferSource();
  node.buffer = data;
  node.connect(context.destination);
  const playAt = Math.max(context.currentTime + 0.025, session.playAt);
  session.playAt = playAt + data.duration;
  node.onended = () => {
    session.scheduled.delete(node);
    node.disconnect();
    if (!session.scheduled.size && !session.closed) playbackFinished();
  };
  session.scheduled.add(node);
  node.start(playAt);
  return (playAt - context.currentTime) * 1000;
}

function canSpeak(session: Connection, generation: number) {
  return !session.closed && generation === session.generation;
}

export type VoiceDisplay = {
  controls: ReactNode;
  visual: ReactNode;
  coach: ReactNode;
  transcript: ReactNode;
  status: string;
};

export function Voice<P extends { version: number }>(
  { availability, workshopId, practiceId, planRevision, step, activeStepId, onPractice, onSessionEnd, onWrap,
    recallParent, onRecall, renderWorkspace, stateVersion, wrapVersion, disconnect, observations, startLabel = "Start voice" }: {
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
    onWrap?: (detail: WrapDetail) => void;
    renderWorkspace?: (display: VoiceDisplay) => ReactNode;
    stateVersion?: number;
    wrapVersion?: number;
    disconnect?: number;
    observations?: WrapDetail["observations"];
    startLabel?: string;
  },
) {
  const connection = useRef<Connection | null>(null);
  const callback = useRef(onPractice);
  const onWrapRef = useRef(onWrap);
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
  const [caption, setCaption] = useState("");
  const [card, setCard] = useState<Card | null>(null);
  const diagram = useStepDiagram(practiceId, step?.id, planRevision, activeStepId);
  const [notice, setNotice] = useState("");
  const [latency, setLatency] = useState<number | null>(null);
  const [nativePlayback, setNativePlayback] = useState("");
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [inspect, setInspect] = useState(false);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [traceStage, setTraceStage] = useState("composition");
  useEffect(() => { callback.current = onPractice; onWrapRef.current = onWrap; }, [onPractice, onWrap]);
  useEffect(() => {
    const session = connection.current;
    if (disconnect && session) finishRef.current?.(session);
  }, [disconnect]);
  useEffect(() => {
    const socket = connection.current?.socket;
    if (practiceId && status === "listening" && socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(availability.pipeline === "b3"
        ? { type: "sync", step_id: step?.id ?? null, plan_revision: planRevision }
        : { type: "sync" }));
    }
  }, [availability.pipeline, planRevision, practiceId, status, stateVersion, step?.id, wrapVersion]);
  useEffect(() => () => { if (connection.current) dispose(connection.current); }, []);

  const visible = diagram.state?.visual;

  useEffect(() => {
    const socket = connection.current?.socket;
    if (availability.pipeline !== "b3" && status === "listening" && step && socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "view", step_id: step.id, plan_revision: planRevision }));
    }
  }, [availability.pipeline, planRevision, status, step]);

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
    const setup: Record<string, number> = {};
    const markSetup = (key: string) => { setup[key] ??= Math.round(performance.now() - startedAt); };
    const session: Connection = { closed: false, scheduled: new Set(), playAt: 0, generation: 0 };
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
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Microphone access requires localhost or HTTPS.");
      const native = availability.pipeline === "b3";
      session.native = native;
      session.liveRecall = native && !practiceId;
      if (!native) {
        session.context = new AudioContext();
        await session.context.resume();
      }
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
      const query = new URLSearchParams({ workshop: workshopId, ...(practiceId ? { practice: practiceId } : {}), inspect: inspect ? "1" : "0" });
      if (recallParent) query.set("parent", recallParent);
      if (native && practiceId && step && planRevision != null) {
        query.set("viewed_step", step.id);
        query.set("plan_revision", String(planRevision));
      }
      const protocol = location.protocol === "https:" ? "wss:" : "ws:";
      const socket = new WebSocket(`${protocol}//${location.host}/api/voice/socket?${query}`);
      session.socket = socket;
      session.startTimer = setTimeout(() => {
        setNotice("Voice could not connect. Start again to retry.");
        finish(session);
      }, 25000);
      function startCapture() {
        if (session.closed || session.captureStarted || !session.backendReady) return;
        if (native && session.peer?.connectionState !== "connected") return;
        session.captureStarted = true;
        clearTimeout(session.startTimer);
        stream.getAudioTracks().forEach((track) => { track.enabled = true; });
        setStatus("listening");
        if (native) {
          markSetup("capture_ms");
          socket.send(JSON.stringify({ type: "native_capture_ready", ...setup }));
        }
      }
      socket.onclose = () => {
        if (!session.closed) {
          setNotice((message) => message || "Voice disconnected. Start again to reconnect.");
          finish(session);
        }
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
              if (!native) stopOutput(session);
              if (native && practiceId && socket.readyState === WebSocket.OPEN) {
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
            case "closing":
              session.closing = true;
              session.stream?.getTracks().forEach((track) => track.stop());
              setStatus("closing");
              setThinking(false);
              setCard({ title: "Practice coach", text: event.text });
              if (!native) setTranscript((items) => [...items, { role: "Coach", text: event.text }]);
              session.drainTimer = setTimeout(() => finish(session), 16000);
              break;
            case "farewell_end":
              session.farewellReady = true;
              if (!session.native && !session.scheduled.size) playbackDone(session);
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
                if (native && practiceId && typeof event.generation === "number" && socket.readyState === WebSocket.OPEN) {
                  socket.send(JSON.stringify({ type: "native_guidance_received", generation: event.generation }));
                }
                if (event.text && !native) {
                  setTranscript((items) => [...items, { role: "Coach", text: event.text }]);
                }
              }
              break;
            case "visual":
              if (event.practice_id === practiceId) diagram.receive(event);
              break;
            case "recall":
              onRecall?.(event.exchange);
              break;
            case "audio":
              if (canSpeak(session, event.generation)) {
                const delay = playChunk(session, event.pcm, () => {
                  setSpeaking(false);
                  playbackDone(session);
                });
                if (delay != null) setSpeaking(true);
                if (delay != null && session.speechEnd != null && session.firstAudio == null) {
                  session.firstAudio = performance.now() + delay;
                  setLatency(Math.max(0, Math.round(session.firstAudio - session.speechEnd)));
                }
              }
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
              if (native && practiceId && typeof event.entry_id === "number" && typeof event.delta === "string") {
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
                    socket.send(JSON.stringify({ type: "native_playback", stage, reply_id: replyId }));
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
                      socket.send(JSON.stringify({ type: "native_playback", stage: "speech_signal_quiet", reply_id: replyId }));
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
            case "inspect":
              setTraces((items) => [...items.slice(-29), event]);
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

      if (native) {
        socket.onopen = () => {
          void (async () => {
            try {
              const peer = new RTCPeerConnection();
              session.peer = peer;
              for (const track of stream.getAudioTracks()) peer.addTrack(track, stream);
              const output = document.createElement("audio");
              output.autoplay = true;
              // Allow a prompt-driven Live greeting before the first learner turn.
              output.muted = false;
              output.hidden = true;
              output.setAttribute("playsinline", "");
              document.body.append(output);
              session.nativeOutput = output;
              peer.ontrack = (event) => {
                if (event.track.kind !== "audio" || session.closed) return;
                session.nativeReceiver = event.receiver;
                output.srcObject = event.streams[0] ?? new MediaStream([event.track]);
                void output.play().catch((error: unknown) => {
                  if (!session.closed && error instanceof DOMException && error.name === "NotAllowedError") {
                    setAudioBlocked(true);
                  }
                });
              };
              peer.onconnectionstatechange = () => {
                if (peer.connectionState === "connected") {
                  markSetup("media_ms");
                  startCapture();
                }
                if (peer.connectionState === "failed") {
                  setNotice("WebRTC failed to connect. Start voice again to retry.");
                  finish(session);
                }
              };
              session.channel = peer.createDataChannel("oai-events");
              await peer.setLocalDescription(await peer.createOffer());
              await gatherIce(peer);
              if (!session.closed && peer.localDescription?.sdp) {
                markSetup("offer_ms");
                socket.send(JSON.stringify({ type: "offer", sdp: peer.localDescription.sdp }));
              }
            } catch {
              if (!session.closed) {
                setNotice("Could not create a WebRTC session.");
                finish(session);
              }
            }
          })();
        };
      } else if (session.context) {
        const context = session.context;
        await context.audioWorklet.addModule("/live-audio-worklet.js");
        if (session.closed) return;
        const worklet = new AudioWorkletNode(context, "live-audio");
        session.worklet = worklet;
        const silence = context.createGain();
        silence.gain.value = 0;
        context.createMediaStreamSource(stream).connect(worklet).connect(silence).connect(context.destination);
        worklet.port.onmessage = ({ data }) => {
          if (data instanceof ArrayBuffer && !session.closed && socket.bufferedAmount < 32_000
              && socket.readyState === WebSocket.OPEN && stream.getAudioTracks()[0]?.enabled) socket.send(data);
        };
      }
    } catch (error) {
      if (!session.closed) {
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
    if (next) {
      if (session.native && !session.liveRecall) clearNativeReply(session);
      else stopOutput(session);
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
  const controls = <GlassSurface className="voice-controls">
    <span className="voice-indicator" data-state={voiceMode}>
      <span className="voice-orb" aria-hidden="true">
        {voiceMode === "speaking" || voiceMode === "listening" ? <AudioLines /> : muted || status === "idle" ? <MicOff /> : <Mic />}
      </span>
      <span role="status">{stateLabel}</span>
    </span>
    <div className="voice-actions">
      {status === "idle"
        ? <Button variant="primary" type="button" disabled={!!availability.unavailable} onClick={() => void start()}>{startLabel}</Button>
        : <>
          {audioBlocked && <Button type="button" onClick={() => void enableNativeAudio()}>Play audio</Button>}
          <Button type="button" aria-label={muted ? "Unmute microphone" : "Mute microphone"} aria-pressed={muted}
            title={muted ? "Unmute microphone" : "Mute microphone"} className="voice-icon-button"
            disabled={status !== "listening"} onClick={toggleMute}>{muted ? <Mic aria-hidden="true" /> : <MicOff aria-hidden="true" />}</Button>
          <Button type="button" aria-label="Disconnect voice" title="Disconnect voice" className="voice-icon-button"
            onClick={disconnectVoice}><Square aria-hidden="true" /></Button>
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
      <dl><dt>Voice pipeline</dt><dd>{availability.pipeline === "b3" ? "B3 · GPT-Live" : availability.pipeline === "b4" ? "B4 · Sarvam" : "Off"}</dd>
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
    ? renderWorkspace({ controls, visual, coach, transcript: conversation, status })
    : <section className="surface flow-panel voice-panel" aria-label="Voice recall">
        {controls}{coach}{conversation}
      </section>}</>;
}
