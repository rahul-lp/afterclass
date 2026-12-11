"use client";

import { Check, UserRound } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/button";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "../../components/ui/dialog";
import { request } from "../../lib/learning-api";
import styles from "./profile-switcher.module.css";

type Profiles = { active: string | null; profiles: Record<string, string> };

function initials(name: string) {
  return name.split(" ").map((part) => part[0]).slice(0, 2).join("");
}

export function ProfileSwitcher() {
  const [container, setContainer] = useState<HTMLElement | null>(null);
  const [data, setData] = useState<Profiles>();
  const [switching, setSwitching] = useState<string>();
  const [error, setError] = useState("");

  async function load() {
    setError("");
    try {
      setData(await request<Profiles>("identity/profiles"));
    } catch {
      setError("Couldn’t load profiles.");
    }
  }

  function openChange(open: boolean) {
    if (switching) return;
    setContainer(open ? document.getElementById("app-shell") : null);
    if (open && !data) void load();
  }

  async function select(profile: string) {
    setSwitching(profile);
    setError("");
    try {
      await request<void>("identity/profiles", "POST", { profile });
      window.location.replace("/");
    } catch {
      setError("Couldn’t switch profiles. Try again.");
      setSwitching(undefined);
    }
  }

  return <Dialog open={!!container} onOpenChange={openChange}>
    <DialogTrigger asChild>
      <Button type="button" className={styles.trigger} aria-label="Switch demo profile" title="Switch demo profile">
        <UserRound aria-hidden="true" />
      </Button>
    </DialogTrigger>
    {container && <DialogContent container={container}>
      <DialogTitle className={styles.title}>Switch profile</DialogTitle>
      {data && <ul className={styles.profiles} aria-busy={!!switching}>
        {Object.entries(data.profiles).map(([id, name]) => {
          const current = data.active === id;
          return <li key={id}>
            <Button type="button" variant="quiet" className={styles.option} aria-current={current ? "true" : undefined}
              disabled={!!switching || current} onClick={() => void select(id)}>
              <span className={styles.avatar} aria-hidden="true">
                {id === "personal" ? <UserRound size={16} /> : initials(name)}
              </span>
              <span>{name}</span>
              {current && <Check className={styles.check} aria-hidden="true" />}
            </Button>
          </li>;
        })}
      </ul>}
      {switching && <p className={styles.status} role="status">Switching to {data?.profiles[switching]}…</p>}
      {error && <p className={styles.status} role="alert">{error}</p>}
      {error && !data && <Button type="button" onClick={() => void load()}>Try again</Button>}
      {!data && !error && <p className={styles.status} role="status">Loading profiles…</p>}
    </DialogContent>}
  </Dialog>;
}
