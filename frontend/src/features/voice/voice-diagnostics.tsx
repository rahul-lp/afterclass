"use client";

import { useState } from "react";
import { Button } from "../../components/button";

export type DiagnosticEvent = {
  stage: string;
  connection: string;
  generation: number;
  server_ms: number;
  utterance?: number;
  [field: string]: unknown;
};

export function VoiceDiagnostics({ startup, events }: {
  startup: Record<string, number | string> | null;
  events: DiagnosticEvent[];
}) {
  const [copyStatus, setCopyStatus] = useState("");
  if (!startup && !events.length) return null;
  const recent = events.filter(({ stage }) => stage !== "input_fragment" && stage !== "output_text").slice(-24);

  async function copy() {
    try {
      await navigator.clipboard.writeText(JSON.stringify({ browser_startup: startup, events }, null, 2));
      setCopyStatus("Diagnostics copied.");
    } catch {
      setCopyStatus("Couldn’t copy diagnostics.");
    }
  }

  return <details>
    <summary>Voice diagnostics</summary>
    <Button type="button" onClick={() => void copy()}>Copy session diagnostics</Button>
    {copyStatus && <p role="status">{copyStatus}</p>}
    {startup && <details>
      <summary>Browser startup</summary>
      <pre className="voice-trace">{JSON.stringify(startup, null, 2)}</pre>
    </details>}
    {recent.map((event, index) => <details key={`${event.server_ms}:${event.stage}:${index}`}>
      <summary>{event.server_ms} ms · {event.stage.replaceAll("_", " ")}</summary>
      <pre className="voice-trace">{JSON.stringify(event, null, 2)}</pre>
    </details>)}
  </details>;
}
