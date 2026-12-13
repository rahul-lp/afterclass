import { ArrowUp } from "lucide-react";
import { type ComponentProps, type ReactNode, useState } from "react";
import { Button } from "./button";

type Props = Omit<ComponentProps<"input">, "value" | "onChange"> & {
  value?: string;
  onChange?: (value: string) => void;
  busy: boolean;
  voiceButton: ReactNode;
  sendLabel: string;
};

export function VoiceInput({ value, onChange, busy, voiceButton, sendLabel, ...props }: Props) {
  const [localDraft, setLocalDraft] = useState("");
  const draft = value ?? localDraft;
  return <div className="question-row">
    <input {...props} required value={draft} onChange={event => (onChange ?? setLocalDraft)(event.target.value)} />
    {draft.trim() ? (
      <Button key="send" type="submit" variant="primary" aria-label={sendLabel} disabled={busy}>
        <ArrowUp aria-hidden="true" />
      </Button>
    ) : voiceButton}
  </div>;
}
