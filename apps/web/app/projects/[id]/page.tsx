"use client";

import Link from "next/link";
import { use, useEffect, useRef, useState } from "react";
import {
  getProject,
  getFeatures,
  type CheckpointPayload,
  type FeaturesResponse,
  type ProjectDetail,
  type UpgradeFeature,
} from "@/lib/api";
import { streamCheckpoint, streamResume } from "@/lib/sse";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { cn } from "@/lib/utils";

type NodeState = "pending" | "running" | "done" | "failed";

const STATUS_STYLES: Record<ProjectDetail["status"], string> = {
  created: "bg-muted text-muted-foreground",
  running: "bg-primary/20 text-primary animate-pulse",
  completed: "bg-green-500/20 text-green-700 dark:text-green-400",
  failed: "bg-destructive/20 text-destructive",
};

const NODE_STATE_STYLES: Record<NodeState, string> = {
  pending: "bg-muted text-muted-foreground",
  running: "bg-primary/20 text-primary animate-pulse",
  done: "bg-green-500/20 text-green-700 dark:text-green-400",
  failed: "bg-destructive/20 text-destructive",
};

function StatusBadge({ status }: { status: ProjectDetail["status"] }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        STATUS_STYLES[status],
      )}
    >
      {status}
    </span>
  );
}

function NodeBadge({ state, label }: { state: NodeState; label: string }) {
  return (
    <li className="flex items-center justify-between text-sm">
      <span className="font-mono">{label}</span>
      <span
        className={cn(
          "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
          NODE_STATE_STYLES[state],
        )}
      >
        {state}
      </span>
    </li>
  );
}

function Section({ title, body }: { title: string; body: string }) {
  return (
    <section className="space-y-1">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-muted-foreground">{body}</p>
    </section>
  );
}

function BulletSection({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <section className="space-y-1">
      <h3 className="font-medium">{title}</h3>
      <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
        {items.map((it, i) => <li key={i}>{it}</li>)}
      </ul>
    </section>
  );
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

const NODE_LABELS: Record<string, string> = {
  ceo: "CEO",
  decision_engine: "Decision Engine",
  researcher: "Researcher (Context7)",
  architect: "Architect",
  critic: "Critic",
  planner: "Planner",
  stack_researcher: "Stack Researcher",
  design_director: "Design Director",
  stack_bootstrapper: "Stack Bootstrapper",
  test_writer: "Test Writer",
  agentic_builder: "Agentic Builder",
  feature_test_writer: "Feature Test Writer",
  feature_builder: "Feature Builder",
  consistency_fixer: "Consistency Fixer",
  code_reviewer: "Code Reviewer",
  docs_writer: "Docs Writer",
  product_manager: "Product Manager",
};

type ResumeLog = { node: string; state: NodeState }[];

export default function ProjectDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [checkpoint, setCheckpoint] = useState<CheckpointPayload | null>(null);
  const [checkpointLoading, setCheckpointLoading] = useState(false);
  const [features, setFeatures] = useState<FeaturesResponse | null>(null);
  const [customName, setCustomName] = useState("");
  const [customDesc, setCustomDesc] = useState("");
  const [resuming, setResuming] = useState(false);
  const [resumeLog, setResumeLog] = useState<ResumeLog>([]);
  const [resumeError, setResumeError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const API_BASE = process.env.NEXT_PUBLIC_ELLORY_API ?? "http://127.0.0.1:8000";

  function loadProject() {
    setLoadError(null);
    getProject(id)
      .then((p) => {
        setProject(p);
        // Load full feature roadmap if the project has been through the planner
        getFeatures(p.id)
          .then((f) => setFeatures(f))
          .catch(() => setFeatures(null));
        // Check for a pending PM checkpoint if the project is still running
        if (p.status === "running") {
          setCheckpointLoading(true);
          fetch(`${API_BASE}/projects/${p.id}/checkpoint`)
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => setCheckpoint(data))
            .catch(() => setCheckpoint(null))
            .finally(() => setCheckpointLoading(false));
        }
      })
      .catch((err) =>
        setLoadError(err instanceof Error ? err.message : "Failed to load project"),
      );
  }

  useEffect(() => {
    loadProject();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  async function handleCheckpoint(featureName: string | null, description?: string) {
    if (!checkpoint) return;
    setCheckpoint(null);
    if (featureName === null) return;

    setCustomName("");
    setCustomDesc("");
    setResumeError(null);
    setResumeLog([]);
    setResuming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      for await (const ev of streamCheckpoint(id, featureName, description, controller.signal)) {
        const payload = JSON.parse(ev.data) as Record<string, unknown>;
        switch (ev.event) {
          case "node_update": {
            const node = payload.node as string;
            setResumeLog((prev) => {
              const existing = prev.findIndex((r) => r.node === node);
              if (existing !== -1) {
                const next = [...prev];
                next[existing] = { node, state: "done" };
                return next;
              }
              return [...prev, { node, state: "done" }];
            });
            break;
          }
          case "checkpoint_pending": {
            setCheckpoint(payload as unknown as CheckpointPayload);
            break;
          }
          case "error": {
            const msg = (payload.error as string) ?? "unknown error";
            setResumeError(msg);
            break;
          }
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        setResumeError(err instanceof Error ? err.message : "Unknown error");
      }
    } finally {
      setResuming(false);
      abortRef.current = null;
      loadProject();
      // Refresh features after upgrade completes
      getFeatures(id).then((f) => setFeatures(f)).catch(() => {});
    }
  }

  async function handleResume() {
    setResumeError(null);
    setResumeLog([]);
    setResuming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      for await (const ev of streamResume(id, controller.signal)) {
        const payload = JSON.parse(ev.data) as Record<string, unknown>;
        switch (ev.event) {
          case "node_update": {
            const node = payload.node as string;
            setResumeLog((prev) => {
              const existing = prev.findIndex((r) => r.node === node);
              if (existing !== -1) {
                const next = [...prev];
                next[existing] = { node, state: "done" };
                return next;
              }
              return [...prev, { node, state: "done" }];
            });
            break;
          }
          case "error": {
            const msg = (payload.error as string) ?? "unknown error";
            setResumeError(msg);
            setResumeLog((prev) =>
              prev.map((r) =>
                r.state === "running" ? { ...r, state: "failed" } : r,
              ),
            );
            break;
          }
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        setResumeError(err instanceof Error ? err.message : "Unknown error");
      }
    } finally {
      setResuming(false);
      abortRef.current = null;
      loadProject();
    }
  }

  function handleAbort() {
    abortRef.current?.abort();
  }

  // A project paused at a PM checkpoint shows the checkpoint card, not the resume button.
  const isAtCheckpoint = !!checkpoint;
  const canResume =
    project &&
    (project.status === "failed" || project.status === "running") &&
    !resuming &&
    !isAtCheckpoint;

  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto max-w-3xl px-6 py-12 space-y-8">

        {/* Back link */}
        <Link
          href="/projects"
          className="text-sm text-muted-foreground hover:text-foreground transition-colors"
        >
          ← All projects
        </Link>

        {loadError && (
          <Card className="border-destructive">
            <CardContent className="pt-6 text-sm text-destructive">{loadError}</CardContent>
          </Card>
        )}

        {!project && !loadError && (
          <p className="text-muted-foreground text-sm">Loading…</p>
        )}

        {project && (
          <>
            {/* Header */}
            <div className="space-y-2">
              <div className="flex items-center gap-3 flex-wrap">
                <h1 className="text-2xl font-bold tracking-tight">{project.title}</h1>
                <StatusBadge status={project.status} />
              </div>
              <p className="text-sm text-muted-foreground">{project.raw_idea}</p>
              <p className="text-xs text-muted-foreground font-mono">
                {project.id.slice(0, 8)} · Created {formatDate(project.created_at)}
              </p>
            </div>

            {/* Failed error + resume */}
            {project.status === "failed" && project.last_run_error && (
              <Card className="border-destructive">
                <CardHeader className="pb-2">
                  <CardTitle className="text-destructive text-sm">Last run failed</CardTitle>
                </CardHeader>
                <CardContent className="text-sm text-muted-foreground font-mono whitespace-pre-wrap">
                  {project.last_run_error}
                </CardContent>
              </Card>
            )}

            {/* Feature upgrade roadmap */}
            {checkpointLoading && (
              <p className="text-sm text-muted-foreground animate-pulse">Loading upgrade roadmap…</p>
            )}
            {features && features.upgrade_roadmap.length > 0 && (
              <Card className={isAtCheckpoint ? "border-primary" : undefined}>
                <CardHeader>
                  <CardTitle className="text-sm">Upgrade roadmap</CardTitle>
                  <CardDescription>
                    {features.upgrade_history.filter((h) => h.status === "completed").length} of {features.upgrade_roadmap.length} upgrades complete
                    {isAtCheckpoint && " · choose a feature to build next"}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-sm">
                  {/* Eligible features */}
                  {features.eligible.length > 0 && (
                    <div className="space-y-2">
                      {features.eligible.map((feature: UpgradeFeature, i: number) => (
                        <div key={i} className="border border-border rounded-md p-3 space-y-1.5">
                          <div className="flex items-start justify-between gap-3">
                            <div className="space-y-1 min-w-0">
                              <div className="flex items-center gap-2 flex-wrap">
                                <span className="font-semibold">{feature.feature_name}</span>
                                <span
                                  className={cn(
                                    "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                                    feature.complexity === "low"
                                      ? "bg-green-500/20 text-green-700 dark:text-green-400"
                                      : feature.complexity === "medium"
                                      ? "bg-amber-500/20 text-amber-700 dark:text-amber-400"
                                      : "bg-primary/20 text-primary",
                                  )}
                                >
                                  {feature.complexity}
                                </span>
                              </div>
                              <p className="text-xs text-muted-foreground">{feature.description}</p>
                            </div>
                            {isAtCheckpoint && !resuming && (
                              <Button
                                size="sm"
                                className="shrink-0"
                                onClick={() => handleCheckpoint(feature.feature_name)}
                              >
                                Build
                              </Button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                  {/* Completed features */}
                  {features.upgrade_history.filter((h) => h.status === "completed").length > 0 && (
                    <div className="space-y-1 pt-1">
                      {features.upgrade_history
                        .filter((h) => h.status === "completed")
                        .map((h, i) => (
                          <div key={i} className="flex items-center gap-2 text-xs text-muted-foreground pl-1">
                            <span className="text-green-600 dark:text-green-400">✓</span>
                            <span>{h.feature_name}</span>
                          </div>
                        ))}
                    </div>
                  )}
                  {/* Ineligible features (locked) */}
                  {features.ineligible.length > 0 && (
                    <div className="space-y-1 pt-1">
                      {features.ineligible.map((feature: UpgradeFeature, i: number) => (
                        <div key={i} className="flex items-center gap-2 text-xs text-muted-foreground pl-1 opacity-50">
                          <span>⏳</span>
                          <span>{feature.feature_name}</span>
                          {feature.requires.length > 0 && (
                            <span className="text-muted-foreground/60">
                              (requires {feature.requires.join(", ")})
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                  {/* Custom feature proposal + stop */}
                  {isAtCheckpoint && !resuming && (
                    <div className="pt-2 border-t border-border space-y-3">
                      <div className="space-y-2">
                        <p className="text-xs font-medium text-muted-foreground">Propose your own feature</p>
                        <div className="space-y-1.5">
                          <Label htmlFor="custom-name" className="text-xs">Feature name</Label>
                          <Input
                            id="custom-name"
                            value={customName}
                            onChange={(e) => setCustomName(e.target.value)}
                            placeholder="e.g. Dark mode toggle"
                            className="h-8 text-sm"
                          />
                        </div>
                        <div className="space-y-1.5">
                          <Label htmlFor="custom-desc" className="text-xs">Description</Label>
                          <Textarea
                            id="custom-desc"
                            value={customDesc}
                            onChange={(e) => setCustomDesc(e.target.value)}
                            placeholder="Describe what should be added and how it should work…"
                            rows={3}
                            className="text-sm resize-none"
                          />
                        </div>
                        <Button
                          size="sm"
                          disabled={customName.trim().length < 3 || customDesc.trim().length < 10}
                          onClick={() => handleCheckpoint(customName.trim(), customDesc.trim())}
                        >
                          Build custom feature
                        </Button>
                      </div>
                      <Button size="sm" variant="ghost" onClick={() => handleCheckpoint(null)}>
                        Stop here, I'm done
                      </Button>
                    </div>
                  )}
                </CardContent>
              </Card>
            )}

            {(canResume || resuming) && (
              <div className="flex items-center gap-3">
                {canResume && (
                  <Button onClick={handleResume}>
                    Resume generation
                  </Button>
                )}
                {resuming && (
                  <Button variant="outline" onClick={handleAbort}>
                    Cancel
                  </Button>
                )}
                {resuming && (
                  <span className="text-sm text-muted-foreground animate-pulse">
                    Resuming…
                  </span>
                )}
              </div>
            )}

            {/* Resume progress log */}
            {(resumeLog.length > 0 || resumeError) && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-sm">Resume progress</CardTitle>
                </CardHeader>
                <CardContent>
                  <ul className="space-y-2">
                    {resumeLog.map((r, i) => (
                      <NodeBadge
                        key={i}
                        state={r.state}
                        label={NODE_LABELS[r.node] ?? r.node}
                      />
                    ))}
                  </ul>
                  {resumeError && (
                    <p className="mt-3 text-sm text-destructive">{resumeError}</p>
                  )}
                </CardContent>
              </Card>
            )}

            {/* Refined idea */}
            {project.refined_idea && (
              <Card>
                <CardHeader>
                  <CardTitle>{project.refined_idea.title}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4 text-sm">
                  <Section title="Target audience" body={project.refined_idea.target_audience} />
                  <Section title="Core problem" body={project.refined_idea.core_problem} />
                  <Section title="Scope" body={project.refined_idea.scope} />
                  <BulletSection title="Key risks" items={project.refined_idea.key_risks} />
                  <BulletSection title="Improvements" items={project.refined_idea.improvements} />
                </CardContent>
              </Card>
            )}

            {/* Decisions */}
            {project.decisions.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle>Decisions</CardTitle>
                  <CardDescription>{project.decisions.length} architectural calls</CardDescription>
                </CardHeader>
                <CardContent className="space-y-6 text-sm">
                  {project.decisions.map((d, i) => (
                    <section key={i} className="space-y-2 border-l-2 border-border pl-4">
                      <div className="space-y-1">
                        <span className="text-xs font-mono text-muted-foreground">#{i + 1}</span>
                        <h3 className="font-semibold">{d.question}</h3>
                      </div>
                      <p>
                        <span className="font-medium">Chose:</span>{" "}
                        <span className="text-muted-foreground">{d.chosen}</span>
                      </p>
                      <p className="text-muted-foreground">{d.rationale}</p>
                      {d.tradeoffs.length > 0 && (
                        <BulletSection title="Tradeoffs" items={d.tradeoffs} />
                      )}
                    </section>
                  ))}
                </CardContent>
              </Card>
            )}

            {/* Architecture */}
            {project.architecture_proposals.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle>Architecture</CardTitle>
                  <CardDescription>
                    {project.architecture_proposals.length} revision
                    {project.architecture_proposals.length !== 1 ? "s" : ""}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4 text-sm">
                  {(() => {
                    const latest = project.architecture_proposals[project.architecture_proposals.length - 1]!;
                    return (
                      <>
                        <Section title="Summary" body={latest.summary} />
                        <Section title="Routing" body={latest.routing_strategy} />
                        {latest.components.length > 0 && (
                          <section className="space-y-1">
                            <h3 className="font-semibold">Components</h3>
                            <ul className="space-y-2">
                              {latest.components.map((c: { name: string; responsibility: string }, i: number) => (
                                <li key={i} className="border-l-2 border-border pl-3 space-y-0.5">
                                  <span className="font-medium">{c.name}</span>
                                  <p className="text-muted-foreground text-xs">{c.responsibility}</p>
                                </li>
                              ))}
                            </ul>
                          </section>
                        )}
                      </>
                    );
                  })()}
                </CardContent>
              </Card>
            )}

            {/* Code reviews */}
            {project.code_reviews.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle>Code Review</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4 text-sm">
                  {project.code_reviews.map((r, i) => (
                    <section key={i} className="space-y-2">
                      <div className="flex items-center gap-2">
                        <span
                          className={cn(
                            "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                            r.approved
                              ? "bg-green-500/20 text-green-700 dark:text-green-400"
                              : "bg-amber-500/20 text-amber-700 dark:text-amber-400",
                          )}
                        >
                          {r.score}/10 {r.approved ? "approved" : "revision required"}
                        </span>
                      </div>
                      <p className="text-muted-foreground">{r.summary}</p>
                      <BulletSection title="Security concerns" items={r.security_concerns} />
                      <BulletSection title="Startup blockers" items={r.startup_blockers} />
                      <BulletSection title="Required fixes" items={r.required_fixes} />
                    </section>
                  ))}
                </CardContent>
              </Card>
            )}
          </>
        )}
      </div>
    </main>
  );
}
