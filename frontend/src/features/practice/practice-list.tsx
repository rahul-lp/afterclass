"use client";

import type { FormEvent } from "react";
import Link from "next/link";
import { Bird, CalendarDays, ChevronRight, Coffee, Layers, Origami, Play } from "lucide-react";
import { Button } from "../../components/button";
import { SectionHeading } from "../../components/page-header";
import type { Workshop } from "../workshops/api";
import { sessionLink, statusLabel, type Practice } from "../workshops/learning-client";

function ActivityIcon({ id }: { id: string }) {
  const Icon = id === "fold-a-standing-swan" ? Bird : id === "fold-a-kite-base" ? Origami :
    id === "brew-a-balanced-cup" ? Coffee : Layers;
  return <span className="activity-icon"><Icon aria-hidden="true" /></span>;
}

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
      <form className="flow-form activity-chooser" onSubmit={start}>
        <fieldset disabled={busy}>
          <legend>{workshop.activities.length > 1 ? "Choose an activity" : "Practice activity"}</legend>
          <div className="activity-grid">
            {workshop.activities.map((activity, index) => (
              <label className="activity-option" key={activity.id} title={activity.description}>
                <ActivityIcon id={activity.id} />
                <span><strong>{activity.id === "fold-a-standing-swan" ? "Fold a swan" :
                  activity.id === "brew-a-balanced-cup" ? "Brew a pour-over" : activity.title}</strong>
                  <small>{activity.steps.length} steps</small>
                </span>
                <input type="radio" name="activity" value={activity.id} defaultChecked={index === 0} />
              </label>
            ))}
          </div>
        </fieldset>
        <Button variant="primary" disabled={busy || !workshop.activities.length}>
          <Play aria-hidden="true" />{busy ? "Starting…" : "Start guided practice"}
        </Button>
      </form>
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
        <div className="session-meta">
          {practice.started_at && <time dateTime={practice.started_at}>
            <CalendarDays aria-hidden="true" />
            {new Date(practice.started_at).toLocaleString("en-US", {
              day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit",
            })}
          </time>}
          <span data-status={practice.status}>{statusLabel[practice.status]}</span>
        </div>
        <div className="session-detail">
          <ActivityIcon id={practice.activity_id} />
          <div>
            <h3>{practice.title}</h3>
            <div className="session-progress">
              <progress aria-label="Steps completed" value={practice.completed_steps} max={practice.steps.length || 1} />
              <small>{practice.completed_steps}/{practice.steps.length} steps</small>
            </div>
          </div>
          <ChevronRight className="row-chevron" aria-hidden="true" />
        </div>
      </Link>
    </li>
  ))}</ul>;
}
