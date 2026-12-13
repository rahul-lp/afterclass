"use client";

import type { FormEvent } from "react";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { Button } from "../../components/button";
import { SectionHeading } from "../../components/page-header";
import type { Workshop } from "../workshops/api";
import { sessionLink, statusLabel, type Practice } from "../workshops/learning-client";

export function PracticeList({ workshop, practices, busy, onStart }: {
  workshop: Workshop;
  practices: Practice[];
  busy: boolean;
  onStart: (activityId: string) => void;
}) {
  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const activity = new FormData(event.currentTarget).get("activity");
    if (typeof activity === "string" && activity) onStart(activity);
  }

  return (
    <section className="tab-content" aria-labelledby="practice-tab">
      <div className="practice-intro surface">
        <form className="flow-form activity-chooser" onSubmit={start}>
          <fieldset disabled={busy}>
            <legend>{workshop.activities.length > 1 ? "Choose an activity" : "Practice activity"}</legend>
            {workshop.activities.map((activity, index) => (
              <label className="activity-option" key={activity.id}>
                <input type="radio" name="activity" value={activity.id} defaultChecked={index === 0} />
                <span><strong>{activity.title}</strong><small>{activity.steps.length} steps · {activity.description}</small></span>
              </label>
            ))}
          </fieldset>
          <Button variant="primary" disabled={busy || !workshop.activities.length}>
            {busy ? "Starting…" : "Start guided practice"}
          </Button>
        </form>
      </div>
      <div className="page-stack">
        <SectionHeading>Session history</SectionHeading>
        {practices.length === 0 ? <p className="surface empty-state">Your practice sessions will appear here.</p>
          : (
            <SessionList practices={practices} />
          )}
      </div>
    </section>
  );
}

export function SessionList({ practices }: { practices: Practice[] }) {
  return <ul className="plain-list page-stack">{practices.map((practice) => (
    <li key={practice.id}>
      <Link className="session-item surface"
        href={sessionLink(practice.workshop_id, practice.id)}>
        <div>
          <h3>{practice.title}</h3>
          <p className="source-label">{statusLabel[practice.status]} · {practice.completed_steps}/{practice.steps.length} steps done</p>
        </div>
        <ChevronRight className="row-chevron" aria-hidden="true" />
      </Link>
    </li>
  ))}</ul>;
}
