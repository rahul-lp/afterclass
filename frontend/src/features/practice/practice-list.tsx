"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { ChevronRight, Compass } from "lucide-react";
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
  const [picking, setPicking] = useState(false);
  const singleActivity = workshop.activities.length === 1;

  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const activity = new FormData(event.currentTarget).get("activity");
    if (typeof activity === "string" && activity) onStart(activity);
  }

  return (
    <section className="tab-content" aria-labelledby="practice-tab">
      <div className="practice-intro surface">
        <div className="page-stack">
          <h2>Practice activities</h2>
          <p>Start a fresh attempt or pick up a saved session below.</p>
        </div>
        {!picking && workshop.activities.length > 0 && <ul className="plain-list practice-activities">
          {workshop.activities.map((activity) => (
            <li key={activity.id}>
              <Compass aria-hidden="true" />
              <div><h3>{activity.title}</h3><p className="source-label">{activity.steps.length} steps</p></div>
            </li>
          ))}
        </ul>}
        {workshop.activities.length > 0 && !picking && (
          <Button variant="primary" type="button" disabled={busy} onClick={() => {
            if (singleActivity) onStart(workshop.activities[0].id);
            else setPicking(true);
          }}>Start new practice session</Button>
        )}
        {picking && (
          <form className="flow-form activity-chooser" onSubmit={start}>
            <fieldset disabled={busy}>
              <legend>Choose an activity</legend>
              {workshop.activities.map((activity, index) => (
                <label className="activity-option" key={activity.id}>
                  <input type="radio" name="activity" value={activity.id} defaultChecked={index === 0} />
                  <span><strong>{activity.title}</strong><small>{activity.description}</small></span>
                </label>
              ))}
            </fieldset>
            <div className="flow-actions">
              <Button type="button" variant="quiet" onClick={() => setPicking(false)} disabled={busy}>Cancel</Button>
              <Button variant="primary" disabled={busy}>Create session</Button>
            </div>
          </form>
        )}
      </div>
      <div className="page-stack">
        <SectionHeading>Session history</SectionHeading>
        {practices.length === 0 ? <p className="surface empty-state">Your practice sessions will appear here.</p>
          : (
            <ul className="plain-list page-stack">{practices.map((practice) => (
              <li key={practice.id}>
                <Link className="session-item surface"
                  href={sessionLink(workshop.summary.id, practice.id)}>
                  <div>
                    <h3>{practice.title}</h3>
                    <p className="source-label">{statusLabel[practice.status]} · {practice.completed_steps}/{practice.steps.length} steps done</p>
                  </div>
                  <ChevronRight className="row-chevron" aria-hidden="true" />
                </Link>
              </li>
            ))}</ul>
          )}
      </div>
    </section>
  );
}
