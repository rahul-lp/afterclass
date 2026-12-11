export type Connection = {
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
  generation: number;
  nativeTimer?: ReturnType<typeof setTimeout>;
  startTimer?: ReturnType<typeof setTimeout>;
  speechEnd?: number;
  firstAudio?: number;
  closing?: boolean;
  farewellReady?: boolean;
  liveRecall?: boolean;
  backendReady?: boolean;
  captureStarted?: boolean;
  drainSent?: boolean;
  drainTimer?: ReturnType<typeof setTimeout>;
};

export function clearNativeReply(session: Connection) {
  session.nativeReplyId = undefined;
  session.nativeReplyQuiet = false;
  clearTimeout(session.nativeTimer);
  clearInterval(session.nativeMonitor);
}

export function stopOutput(session: Connection) {
  clearNativeReply(session);
  if (session.nativeOutput) session.nativeOutput.muted = true;
}

export function dispose(session: Connection) {
  if (session.closed) return;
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
}

async function gatherIce(peer: RTCPeerConnection) {
  if (peer.iceGatheringState === "complete") return "complete";
  return new Promise<"complete" | "deadline">((resolve) => {
    const stop = (result: "complete" | "deadline") => {
      clearTimeout(timer);
      peer.removeEventListener("icegatheringstatechange", check);
      resolve(result);
    };
    const check = () => { if (peer.iceGatheringState === "complete") stop("complete"); };
    const timer = setTimeout(() => stop("deadline"), 2500);
    peer.addEventListener("icegatheringstatechange", check);
  });
}

export function canSpeak(session: Connection, generation: number) {
  return !session.closed && generation === session.generation;
}


type PeerEvents = {
  onConnected: () => void;
  onMark: (mark: "offer_created_ms" | "ice_started_ms" | "ice_done_ms") => void;
  onIceResult: (result: "complete" | "deadline") => void;
  onOffer: (sdp: string) => void;
  onAudioBlocked: () => void;
  onFailed: () => void;
};

export async function connectPeer(session: Connection, stream: MediaStream, events: PeerEvents) {
  if (session.closed) return;
  try {
    const peer = new RTCPeerConnection();
    session.peer = peer;
    for (const track of stream.getAudioTracks()) peer.addTrack(track, stream);

    const output = document.createElement("audio");
    output.autoplay = true;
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
          events.onAudioBlocked();
        }
      });
    };
    peer.onconnectionstatechange = () => {
      if (session.closed) return;
      if (peer.connectionState === "connected") events.onConnected();
      if (peer.connectionState === "failed") events.onFailed();
    };

    session.channel = peer.createDataChannel("oai-events");
    const offer = await peer.createOffer();
    events.onMark("offer_created_ms");
    await peer.setLocalDescription(offer);
    events.onMark("ice_started_ms");
    events.onIceResult(await gatherIce(peer));
    events.onMark("ice_done_ms");
    if (!session.closed && session.socket?.readyState === WebSocket.OPEN && peer.localDescription?.sdp) {
      events.onOffer(peer.localDescription.sdp);
    }
  } catch {
    if (!session.closed) events.onFailed();
  }
}
