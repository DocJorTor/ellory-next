"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { streamCheckpoint, streamGenerate } from "@/lib/sse";
import type {
  ArchitectureProposal,
  BootstrapStep,
  BuildPhase,
  CheckpointPayload,
  CodeReviewEntry,
  CriticReview,
  Decision,
  DesignBrief,
  FixerPass,
  ImplementationPlan,
  RefinedIdea,
  ResearchNote,
  SetupDocs,
  TestLogEntry,
  UpgradeFeature,
  UpgradeHistoryEntry,
} from "@/lib/api";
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

type TimelineRow = {
  id: string;
  label: string;
  state: NodeState;
};

function baseTimeline(): TimelineRow[] {
  return [
    { id: "ceo", label: "CEO", state: "pending" },
    { id: "decision_engine_1", label: "Decision 1", state: "pending" },
    { id: "decision_engine_2", label: "Decision 2", state: "pending" },
    { id: "decision_engine_3", label: "Decision 3", state: "pending" },
    { id: "researcher", label: "Researcher (Context7)", state: "pending" },
    { id: "architect_1", label: "Architect", state: "pending" },
    { id: "critic_1", label: "Critic", state: "pending" },
    { id: "planner", label: "Planner", state: "pending" },
    { id: "stack_researcher", label: "Stack Researcher", state: "pending" },
    { id: "design_director", label: "Design Director", state: "pending" },
    { id: "stack_bootstrapper", label: "Stack Bootstrapper", state: "pending" },
    { id: "test_writer", label: "Test Writer", state: "pending" },
    { id: "agentic_builder", label: "Agentic Builder", state: "pending" },
    { id: "consistency_fixer", label: "Consistency Fixer", state: "pending" },
    { id: "code_reviewer", label: "Code Reviewer", state: "pending" },
    { id: "docs_writer", label: "Docs Writer", state: "pending" },
  ];
}

export default function Home() {
  const [idea, setIdea] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refined, setRefined] = useState<RefinedIdea | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [proposals, setProposals] = useState<ArchitectureProposal[]>([]);
  const [reviews, setReviews] = useState<CriticReview[]>([]);
  const [research, setResearch] = useState<ResearchNote[]>([]);
  const [plan, setPlan] = useState<ImplementationPlan | null>(null);
  const [designBrief, setDesignBrief] = useState<DesignBrief | null>(null);
  const [bootstrapLog, setBootstrapLog] = useState<BootstrapStep[]>([]);
  const [buildLog, setBuildLog] = useState<BuildPhase[]>([]);
  const [fixerPasses, setFixerPasses] = useState<FixerPass[]>([]);
  const [codeReviews, setCodeReviews] = useState<CodeReviewEntry[]>([]);
  const [setupDocs, setSetupDocs] = useState<SetupDocs | null>(null);
  const [testLog, setTestLog] = useState<TestLogEntry[]>([]);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [timeline, setTimeline] = useState<TimelineRow[]>(baseTimeline());
  const [checkpoint, setCheckpoint] = useState<CheckpointPayload | null>(null);
  const [upgradeHistory, setUpgradeHistory] = useState<UpgradeHistoryEntry[]>([]);
  const [customName, setCustomName] = useState("");
  const [customDesc, setCustomDesc] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  function setRow(id: string, state: NodeState) {
    setTimeline((prev) => prev.map((r) => (r.id === id ? { ...r, state } : r)));
  }

  function insertBeforePlanner(row: TimelineRow) {
    setTimeline((prev) => {
      const idx = prev.findIndex((r) => r.id === "planner");
      if (idx === -1) return [...prev, row];
      const next = [...prev];
      next.splice(idx, 0, row);
      return next;
    });
  }

  function setLastTimelineStateOn(id: string, state: NodeState) {
    setTimeline((prev) => prev.map((r) => (r.id === id ? { ...r, state } : r)));
  }

  function startNext(afterId: string | null) {
    setTimeline((prev) => {
      const rows = [...prev];
      const afterIdx = afterId ? rows.findIndex((r) => r.id === afterId) : -1;
      for (let i = afterIdx + 1; i < rows.length; i++) {
        if (rows[i]!.state === "pending") {
          rows[i] = { ...rows[i]!, state: "running" };
          break;
        }
      }
      return rows;
    });
  }

  async function handleCheckpoint(featureName: string | null, description?: string) {
    if (!projectId || !checkpoint) return;
    setCheckpoint(null);

    if (featureName === null) return;

    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    const rowBase = featureName.toLowerCase().replace(/\s+/g, "_");
    const testRowId = `test_${rowBase}`;
    const buildRowId = `build_${rowBase}`;
    const fixRowId = `fix_${rowBase}`;
    setTimeline((prev) => [
      ...prev,
      { id: testRowId, label: `Tests: ${featureName}`, state: "running" as NodeState },
      { id: buildRowId, label: `Build: ${featureName}`, state: "pending" as NodeState },
      { id: fixRowId, label: `Fix: ${featureName}`, state: "pending" as NodeState },
    ]);

    try {
      for await (const ev of streamCheckpoint(projectId, featureName, description, controller.signal)) {
        const payload = JSON.parse(ev.data) as Record<string, unknown>;
        switch (ev.event) {
          case "node_update": {
            const node = payload.node as string;
            const updates = payload.updates as Record<string, unknown>;
            if (node === "feature_test_writer") {
              setRow(testRowId, "done");
              setRow(buildRowId, "running");
              const newTests = updates.test_log as TestLogEntry[] | undefined;
              if (Array.isArray(newTests) && newTests.length > 0) {
                setTestLog((prev) => [...prev, ...newTests]);
              }
            } else if (node === "feature_builder") {
              setRow(buildRowId, "done");
              setRow(fixRowId, "running");
              const newBuild = updates.build_log as BuildPhase[] | undefined;
              if (Array.isArray(newBuild) && newBuild.length > 0) {
                setBuildLog((prev) => [...prev, ...newBuild]);
              }
              const newUpgrade = updates.upgrade_history as UpgradeHistoryEntry[] | undefined;
              if (Array.isArray(newUpgrade)) {
                setUpgradeHistory((prev) => [...prev, ...newUpgrade]);
              }
            } else if (node === "consistency_fixer") {
              setRow(fixRowId, "done");
              const newFixer = updates.fixer_passes as FixerPass[] | undefined;
              if (Array.isArray(newFixer) && newFixer.length > 0) {
                setFixerPasses((prev) => [...prev, ...newFixer]);
              }
            }
            break;
          }
          case "checkpoint_pending": {
            const cp = payload as unknown as CheckpointPayload;
            setCheckpoint(cp);
            break;
          }
          case "done": {
            const uh = payload.upgrade_history as UpgradeHistoryEntry[] | undefined;
            if (uh && uh.length > 0) setUpgradeHistory(uh);
            const tl = payload.test_log as TestLogEntry[] | undefined;
            if (tl && tl.length > 0) setTestLog(tl);
            break;
          }
          case "error": {
            const msg = (payload.error as string) ?? "unknown error";
            setError(msg);
            setTimeline((prev) =>
              prev.map((r) =>
                (r.id === testRowId || r.id === buildRowId || r.id === fixRowId) && r.state !== "done"
                  ? { ...r, state: "failed" as NodeState }
                  : r,
              ),
            );
            break;
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setRefined(null);
    setDecisions([]);
    setProposals([]);
    setReviews([]);
    setResearch([]);
    setPlan(null);
    setDesignBrief(null);
    setBootstrapLog([]);
    setTestLog([]);
    setBuildLog([]);
    setFixerPasses([]);
    setCodeReviews([]);
    setSetupDocs(null);
    setProjectId(null);
    setTimeline(baseTimeline());
    setCheckpoint(null);
    setUpgradeHistory([]);
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    let decisionIter = 0;
    let architectIter = 0;
    let criticIter = 0;

    try {
      for await (const ev of streamGenerate(idea, controller.signal)) {
        const payload = JSON.parse(ev.data) as Record<string, unknown>;
        switch (ev.event) {
          case "project": {
            setProjectId(payload.project_id as string);
            setRow("ceo", "running");
            break;
          }
          case "node_update": {
            const node = payload.node as string;
            const updates = payload.updates as Record<string, unknown>;

            if (node === "ceo") {
              setRow("ceo", "done");
              if (updates.refined_idea) {
                setRefined(updates.refined_idea as RefinedIdea);
              }
              startNext("ceo");
            } else if (node === "decision_engine") {
              decisionIter += 1;
              const rowId = `decision_engine_${decisionIter}`;
              setRow(rowId, "done");
              const newDecisions = updates.decisions as Decision[] | undefined;
              if (Array.isArray(newDecisions) && newDecisions.length > 0) {
                setDecisions((prev) => [...prev, ...newDecisions]);
              }
              startNext(rowId);
            } else if (node === "researcher") {
              setRow("researcher", "done");
              const newResearch = updates.research_notes as
                | ResearchNote[]
                | undefined;
              if (Array.isArray(newResearch) && newResearch.length > 0) {
                setResearch((prev) => [...prev, ...newResearch]);
              }
              startNext("researcher");
            } else if (node === "architect") {
              architectIter += 1;
              const rowId = `architect_${architectIter}`;
              setRow(rowId, "done");
              const newProposals = updates.architecture_proposals as
                | ArchitectureProposal[]
                | undefined;
              if (Array.isArray(newProposals) && newProposals.length > 0) {
                setProposals((prev) => [...prev, ...newProposals]);
              }
              startNext(rowId);
            } else if (node === "critic") {
              criticIter += 1;
              const rowId = `critic_${criticIter}`;
              setRow(rowId, "done");
              const newReviews = updates.critic_reviews as CriticReview[] | undefined;
              if (Array.isArray(newReviews) && newReviews.length > 0) {
                setReviews((prev) => [...prev, ...newReviews]);
                const last = newReviews[newReviews.length - 1]!;
                // If not approved and we haven't hit the backend's max (3) yet,
                // pre-append the next Architect + Critic rows so the user can
                // see what's coming. The sole place these rows are added.
                if (!last.approved && architectIter < 3) {
                  insertBeforePlanner({
                    id: `architect_${architectIter + 1}`,
                    label: `Architect rev ${architectIter + 1}`,
                    state: "pending",
                  });
                  insertBeforePlanner({
                    id: `critic_${criticIter + 1}`,
                    label: `Critic rev ${criticIter + 1}`,
                    state: "pending",
                  });
                  startNext(rowId);
                } else {
                  // Approved OR max revisions reached — planner is next.
                  startNext(rowId);
                }
              }
            } else if (node === "planner") {
              setRow("planner", "done");
              const newPlan = updates.implementation_plan as
                | ImplementationPlan
                | undefined;
              if (newPlan) setPlan(newPlan);
              startNext("planner");
            } else if (node === "stack_researcher") {
              setRow("stack_researcher", "done");
              startNext("stack_researcher");
            } else if (node === "design_director") {
              setRow("design_director", "done");
              const newBrief = updates.design_brief as DesignBrief | undefined;
              if (newBrief) setDesignBrief(newBrief);
              startNext("design_director");
            } else if (node === "stack_bootstrapper") {
              setRow("stack_bootstrapper", "done");
              const newLog = updates.bootstrap_log as BootstrapStep[] | undefined;
              if (Array.isArray(newLog) && newLog.length > 0) {
                setBootstrapLog((prev) => [...prev, ...newLog]);
              }
              startNext("stack_bootstrapper");
            } else if (node === "test_writer") {
              setRow("test_writer", "done");
              const newTests = updates.test_log as TestLogEntry[] | undefined;
              if (Array.isArray(newTests) && newTests.length > 0) {
                setTestLog((prev) => [...prev, ...newTests]);
              }
              startNext("test_writer");
            } else if (node === "agentic_builder") {
              setRow("agentic_builder", "done");
              const newBuild = updates.build_log as BuildPhase[] | undefined;
              if (Array.isArray(newBuild) && newBuild.length > 0) {
                setBuildLog((prev) => [...prev, ...newBuild]);
              }
              startNext("agentic_builder");
            } else if (node === "consistency_fixer") {
              setRow("consistency_fixer", "done");
              const newFixer = updates.fixer_passes as FixerPass[] | undefined;
              if (Array.isArray(newFixer) && newFixer.length > 0) {
                setFixerPasses((prev) => [...prev, ...newFixer]);
              }
              startNext("consistency_fixer");
            } else if (node === "code_reviewer") {
              setRow("code_reviewer", "done");
              const newReviews = updates.code_reviews as
                | CodeReviewEntry[]
                | undefined;
              if (Array.isArray(newReviews) && newReviews.length > 0) {
                setCodeReviews((prev) => [...prev, ...newReviews]);
              }
              startNext("code_reviewer");
            } else if (node === "docs_writer") {
              setRow("docs_writer", "done");
              const docs = updates.setup_docs as SetupDocs | undefined;
              if (docs) setSetupDocs(docs);
            }
            break;
          }
          case "done": {
            const r = payload.refined_idea as RefinedIdea | undefined;
            if (r) setRefined(r);
            const ds = payload.decisions as Decision[] | undefined;
            if (ds && ds.length > 0) setDecisions(ds);
            const ps = payload.architecture_proposals as ArchitectureProposal[] | undefined;
            if (ps && ps.length > 0) setProposals(ps);
            const rs = payload.critic_reviews as CriticReview[] | undefined;
            if (rs && rs.length > 0) setReviews(rs);
            const rn = payload.research_notes as ResearchNote[] | undefined;
            if (rn && rn.length > 0) setResearch(rn);
            const pl = payload.implementation_plan as ImplementationPlan | null | undefined;
            if (pl) setPlan(pl);
            const db = payload.design_brief as DesignBrief | null | undefined;
            if (db) setDesignBrief(db);
            const bl = payload.bootstrap_log as BootstrapStep[] | undefined;
            if (bl && bl.length > 0) setBootstrapLog(bl);
            const tl = payload.test_log as TestLogEntry[] | undefined;
            if (tl && tl.length > 0) setTestLog(tl);
            const bu = payload.build_log as BuildPhase[] | undefined;
            if (bu && bu.length > 0) setBuildLog(bu);
            const fx = payload.fixer_passes as FixerPass[] | undefined;
            if (fx && fx.length > 0) setFixerPasses(fx);
            const cr = payload.code_reviews as CodeReviewEntry[] | undefined;
            if (cr && cr.length > 0) setCodeReviews(cr);
            const sd = payload.setup_docs as SetupDocs | null | undefined;
            if (sd) setSetupDocs(sd);
            const uh = payload.upgrade_history as UpgradeHistoryEntry[] | undefined;
            if (uh && uh.length > 0) setUpgradeHistory(uh);
            break;
          }
          case "checkpoint_pending": {
            const cp = payload as unknown as CheckpointPayload;
            setCheckpoint(cp);
            // Mark product_manager row as done (add it if not already present)
            setTimeline((prev) => {
              const hasPm = prev.some((r) => r.id === "product_manager");
              const next = hasPm
                ? prev.map((r) => r.id === "product_manager" ? { ...r, state: "done" as NodeState } : r)
                : [...prev, { id: "product_manager", label: "Product Manager", state: "done" as NodeState }];
              return next;
            });
            break;
          }
          case "error": {
            const msg = (payload.error as string) ?? "unknown error";
            setError(msg);
            setTimeline((prev) =>
              prev.map((r) =>
                r.state === "running" || r.state === "pending"
                  ? { ...r, state: "failed" as NodeState }
                  : r,
              ),
            );
            break;
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  const latestProposal = proposals[proposals.length - 1] ?? null;

  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto max-w-3xl px-6 py-16 space-y-10">
        <header className="space-y-2">
          <p className="text-muted-foreground">
            Submit a product idea. CEO refines it. Decision Engine makes the
            three most important architectural calls. Architect proposes a
            system; Critic reviews until score ≥9 or 3 revisions.
          </p>
        </header>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="idea">Your idea</Label>
            <Textarea
              id="idea"
              value={idea}
              onChange={(e) => setIdea(e.target.value)}
              placeholder="e.g. An app that helps roommates split bills fairly, including recurring utilities and one-off shared purchases."
              rows={6}
              minLength={10}
              required
              disabled={streaming}
            />
          </div>
          <Button
            type="submit"
            disabled={streaming || idea.length < 10}
            suppressHydrationWarning
          >
            {streaming ? "Streaming…" : "Refine idea"}
          </Button>
        </form>

        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Pipeline</CardTitle>
            {projectId && (
              <CardDescription className="font-mono text-xs">
                project {projectId.slice(0, 8)}
              </CardDescription>
            )}
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {timeline.map((t) => (
                <li key={t.id} className="flex items-center justify-between text-sm">
                  <span className="font-mono">{t.label}</span>
                  <StateBadge state={t.state} />
                </li>
              ))}
            </ul>
            {!streaming && projectId && (
              <div className="mt-4 pt-4 border-t border-border">
                <Link
                  href={`/projects/${projectId}`}
                  className="text-sm font-medium text-primary hover:underline"
                >
                  View project →
                </Link>
              </div>
            )}
          </CardContent>
        </Card>

        {checkpoint && !streaming && (
          <Card className="border-primary">
            <CardHeader>
              <CardTitle className="text-sm">Available upgrades</CardTitle>
              <CardDescription>
                {checkpoint.completed.length} of {checkpoint.total} upgrades complete — choose a feature to build next
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {/* Eligible features */}
              {checkpoint.eligible_features.map((feature: UpgradeFeature, i: number) => (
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
                    <Button
                      size="sm"
                      className="shrink-0"
                      onClick={() => handleCheckpoint(feature.feature_name)}
                    >
                      Build
                    </Button>
                  </div>
                </div>
              ))}
              {/* Completed features */}
              {checkpoint.completed.length > 0 && (
                <div className="space-y-1 pt-1">
                  {checkpoint.completed.map((h, i) => (
                    <div key={i} className="flex items-center gap-2 text-xs text-muted-foreground pl-1">
                      <span className="text-green-600 dark:text-green-400">✓</span>
                      <span>{h.feature_name}</span>
                    </div>
                  ))}
                </div>
              )}
              {/* Custom feature + stop */}
              <div className="pt-2 border-t border-border space-y-3">
                <div className="space-y-2">
                  <p className="text-xs font-medium text-muted-foreground">Propose your own feature</p>
                  <div className="space-y-1.5">
                    <Label htmlFor="custom-name-home" className="text-xs">Feature name</Label>
                    <Input
                      id="custom-name-home"
                      value={customName}
                      onChange={(e) => setCustomName(e.target.value)}
                      placeholder="e.g. Dark mode toggle"
                      className="h-8 text-sm"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="custom-desc-home" className="text-xs">Description</Label>
                    <Textarea
                      id="custom-desc-home"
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
                    onClick={() => {
                      handleCheckpoint(customName.trim(), customDesc.trim());
                      setCustomName("");
                      setCustomDesc("");
                    }}
                  >
                    Build custom feature
                  </Button>
                </div>
                <Button size="sm" variant="ghost" onClick={() => handleCheckpoint(null)}>
                  Stop here, I&apos;m done
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {error && (
          <Card className="border-destructive">
            <CardHeader>
              <CardTitle className="text-destructive">Error</CardTitle>
            </CardHeader>
            <CardContent className="text-sm">{error}</CardContent>
          </Card>
        )}

        {refined && (
          <Card>
            <CardHeader>
              <CardTitle>{refined.title}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6 text-sm">
              <Section title="Target audience" body={refined.target_audience} />
              <Section title="Core problem" body={refined.core_problem} />
              <Section title="Scope" body={refined.scope} />
              <BulletSection title="Key risks" items={refined.key_risks} />
              <BulletSection title="Improvements" items={refined.improvements} />
            </CardContent>
          </Card>
        )}

        {decisions.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Decisions</CardTitle>
              <CardDescription>
                Top {decisions.length} architectural calls made before design.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6 text-sm">
              {decisions.map((d, i) => (
                <section key={i} className="space-y-2 border-l-2 border-border pl-4">
                  <div className="space-y-1">
                    <span className="text-xs font-mono text-muted-foreground">#{i + 1}</span>
                    <h3 className="font-semibold">{d.question}</h3>
                  </div>
                  <p>
                    <span className="font-medium">Chose:</span>{" "}
                    <span className="text-muted-foreground">{d.chosen}</span>
                  </p>
                  <p>
                    <span className="font-medium">Rationale:</span>{" "}
                    <span className="text-muted-foreground">{d.rationale}</span>
                  </p>
                  {d.options_considered.length > 0 && (
                    <BulletSection title="Considered" items={d.options_considered} inline />
                  )}
                  {d.tradeoffs.length > 0 && (
                    <BulletSection title="Tradeoffs" items={d.tradeoffs} inline />
                  )}
                </section>
              ))}
            </CardContent>
          </Card>
        )}

        {latestProposal && (
          <Card>
            <CardHeader>
              <CardTitle>Architecture</CardTitle>
              <CardDescription>
                {proposals.length > 1
                  ? `Revision ${proposals.length} (of ${proposals.length})`
                  : "Revision 1"}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6 text-sm">
              <Section title="Summary" body={latestProposal.summary} />

              <section className="space-y-2">
                <h3 className="font-semibold">Components</h3>
                <ul className="space-y-3">
                  {latestProposal.components.map((c, i) => (
                    <li key={i} className="border-l-2 border-border pl-4 space-y-1">
                      <div className="font-medium">{c.name}</div>
                      <div className="text-muted-foreground">{c.responsibility}</div>
                      <div className="text-xs">
                        <span className="font-medium">Stack:</span>{" "}
                        <span className="text-muted-foreground">{c.stack}</span>
                      </div>
                      {c.interactions.length > 0 && (
                        <div className="text-xs">
                          <span className="font-medium">Interacts with:</span>{" "}
                          <span className="text-muted-foreground">
                            {c.interactions.join(", ")}
                          </span>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </section>

              <section className="space-y-2">
                <h3 className="font-semibold">Data model</h3>
                <ul className="space-y-2">
                  {latestProposal.data_model.map((e, i) => (
                    <li key={i} className="border-l-2 border-border pl-4">
                      <div className="font-medium">{e.name}</div>
                      <div className="text-xs text-muted-foreground">
                        {e.key_fields.join(", ")}
                      </div>
                      {e.relationships.length > 0 && (
                        <div className="text-xs text-muted-foreground">
                          Relationships: {e.relationships.join("; ")}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </section>

              <Section title="Routing strategy" body={latestProposal.routing_strategy} />

              {latestProposal.integration_points.length > 0 && (
                <BulletSection title="Integration points" items={latestProposal.integration_points} />
              )}
              {latestProposal.open_questions.length > 0 && (
                <BulletSection title="Open questions" items={latestProposal.open_questions} />
              )}
              {latestProposal.revision_notes && (
                <Section title="Revision notes" body={latestProposal.revision_notes} />
              )}
            </CardContent>
          </Card>
        )}

        {designBrief && (
          <Card>
            <CardHeader>
              <CardTitle>Design Brief</CardTitle>
              <CardDescription>{designBrief.direction_summary}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-sm">
              <section className="space-y-2">
                <h3 className="font-semibold">Installed shadcn components</h3>
                <div className="flex flex-wrap gap-1.5">
                  {designBrief.required_shadcn_components.map((c) => (
                    <code
                      key={c}
                      className="inline-flex items-center rounded-md border border-border px-1.5 py-0.5 text-xs font-mono"
                    >
                      {c}
                    </code>
                  ))}
                </div>
              </section>
              <section className="space-y-2">
                <h3 className="font-semibold">Palette</h3>
                <ul className="grid grid-cols-1 gap-1">
                  {designBrief.palette.map((c) => (
                    <li key={c.name} className="flex items-center gap-3 text-xs font-mono">
                      <span
                        className="h-4 w-4 rounded-sm border border-border"
                        style={{ backgroundColor: c.light }}
                      />
                      <span
                        className="h-4 w-4 rounded-sm border border-border"
                        style={{ backgroundColor: c.dark }}
                      />
                      <span className="text-muted-foreground">--{c.name}</span>
                      <span className="text-muted-foreground/70">{c.light} / {c.dark}</span>
                    </li>
                  ))}
                </ul>
              </section>
              {designBrief.typography.length > 0 && (
                <section className="space-y-2">
                  <h3 className="font-semibold">Typography</h3>
                  <ul className="space-y-1">
                    {designBrief.typography.map((t, i) => (
                      <li key={i} className="text-xs">
                        <span className="font-mono text-muted-foreground">{t.element}</span>{" "}
                        → <span className="font-mono text-muted-foreground/80">{t.classes}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {designBrief.layout_patterns.length > 0 && (
                <BulletSection title="Layout patterns" items={designBrief.layout_patterns} />
              )}
              {designBrief.anti_patterns.length > 0 && (
                <BulletSection title="Anti-patterns (do not do these)" items={designBrief.anti_patterns} />
              )}
            </CardContent>
          </Card>
        )}

        {codeReviews.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Code Review</CardTitle>
              <CardDescription>
                Final quality gate — score {codeReviews[codeReviews.length - 1]?.score}/10
                {" · "}
                {codeReviews[codeReviews.length - 1]?.approved ? "approved ✓" : "blocked ✗"}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5 text-sm">
              {codeReviews.map((r, i) => (
                <section key={i} className="space-y-3 border-l-2 border-border pl-4">
                  <div className="flex items-center gap-2">
                    <span
                      className={cn(
                        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                        r.approved
                          ? "bg-green-500/20 text-green-700 dark:text-green-400"
                          : r.score >= 5
                          ? "bg-amber-500/20 text-amber-700 dark:text-amber-400"
                          : "bg-destructive/20 text-destructive",
                      )}
                    >
                      {r.score}/10 {r.approved ? "approved" : "revision required"}
                    </span>
                  </div>
                  <p className="text-muted-foreground">{r.summary}</p>
                  {r.startup_blockers.length > 0 && (
                    <BulletSection title="Startup blockers" items={r.startup_blockers} inline />
                  )}
                  {r.security_concerns.length > 0 && (
                    <BulletSection title="Security concerns" items={r.security_concerns} inline />
                  )}
                  {r.antipatterns.length > 0 && (
                    <BulletSection title="Antipatterns" items={r.antipatterns} inline />
                  )}
                  {r.best_practice_violations.length > 0 && (
                    <BulletSection title="Best-practice violations" items={r.best_practice_violations} inline />
                  )}
                  {r.required_fixes.length > 0 && (
                    <BulletSection title="Required fixes" items={r.required_fixes} inline />
                  )}
                </section>
              ))}
            </CardContent>
          </Card>
        )}

        {fixerPasses.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Consistency Fixer</CardTitle>
              <CardDescription>
                {fixerPasses.length} pass{fixerPasses.length === 1 ? "" : "es"}
                {" · "}
                {(() => {
                  const last = fixerPasses[fixerPasses.length - 1];
                  if (!last) return null;
                  return [
                    last.typecheck_passing ? "tsc ✓" : "tsc ✗",
                    last.lint_passing ? "lint ✓" : "lint ✗",
                    last.tests_passing !== undefined
                      ? (last.tests_passing ? "tests ✓" : "tests ✗")
                      : null,
                  ].filter(Boolean).join("  ");
                })()}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {fixerPasses.map((p, i) => (
                <details key={i} className="border-l-2 border-border pl-4">
                  <summary className="cursor-pointer space-x-2">
                    <span className="text-xs font-mono text-muted-foreground">
                      pass {p.pass}
                    </span>
                    <span
                      className={cn(
                        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                        p.status === "clean"
                          ? "bg-green-500/20 text-green-700 dark:text-green-400"
                          : p.status === "remaining" || p.status === "fixed"
                          ? "bg-amber-500/20 text-amber-700 dark:text-amber-400"
                          : "bg-destructive/20 text-destructive",
                      )}
                    >
                      {p.status}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {p.files_written.length}f · {p.message_count}m · {p.duration_s}s
                      {" · "}tsc{p.typecheck_exit} lint{p.lint_exit}
                      {p.tests_exit !== undefined ? ` tests${p.tests_exit}` : ""}
                    </span>
                  </summary>
                  <div className="mt-2 space-y-2">
                    {p.error && (
                      <div className="text-xs text-destructive">{p.error}</div>
                    )}
                    {p.final_summary && (
                      <pre className="whitespace-pre-wrap text-xs text-muted-foreground max-h-40 overflow-auto">
                        {p.final_summary}
                      </pre>
                    )}
                    {p.files_written.length > 0 && (
                      <div>
                        <div className="text-xs font-medium">files touched</div>
                        <ul className="text-xs font-mono text-muted-foreground">
                          {p.files_written.map((f, j) => (
                            <li key={j}>{f}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                </details>
              ))}
            </CardContent>
          </Card>
        )}

        {testLog.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Test Writer</CardTitle>
              <CardDescription>
                {testLog.reduce((n, t) => n + t.files_written.length, 0)} test file
                {testLog.reduce((n, t) => n + t.files_written.length, 0) !== 1 ? "s" : ""} written
                {" · "}{testLog.filter((t) => t.status === "completed").length}/{testLog.length} runs completed
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {testLog.map((t, i) => (
                <details key={i} className="border-l-2 border-border pl-4">
                  <summary className="cursor-pointer space-x-2">
                    <span className="text-xs font-mono text-muted-foreground">
                      {t.type === "feature_tests" && t.feature ? t.feature : "MVP tests"}
                    </span>
                    <span
                      className={cn(
                        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                        t.status === "completed"
                          ? "bg-green-500/20 text-green-700 dark:text-green-400"
                          : "bg-destructive/20 text-destructive",
                      )}
                    >
                      {t.status}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {t.files_written.length} file{t.files_written.length !== 1 ? "s" : ""} · {t.duration_s}s
                    </span>
                  </summary>
                  <div className="mt-2 space-y-2">
                    {t.files_written.length > 0 && (
                      <div>
                        <div className="text-xs font-medium">test files written</div>
                        <ul className="text-xs font-mono text-muted-foreground">
                          {t.files_written.map((f, j) => (
                            <li key={j}>{f}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {t.final_summary && (
                      <pre className="whitespace-pre-wrap text-xs text-muted-foreground max-h-40 overflow-auto">
                        {t.final_summary}
                      </pre>
                    )}
                  </div>
                </details>
              ))}
            </CardContent>
          </Card>
        )}

        {buildLog.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Builder</CardTitle>
              <CardDescription>
                {buildLog.filter((p) => p.status === "completed").length}/{buildLog.length} phases completed
                {" · "}
                {buildLog.reduce((n, p) => n + p.files_written.length, 0)} files written
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-sm">
              {buildLog.map((p, i) => (
                <details key={i} className="border-l-2 border-border pl-4">
                  <summary className="cursor-pointer space-x-2">
                    <span className="text-xs font-mono text-muted-foreground">
                      #{i + 1}
                    </span>
                    <span className="font-semibold">{p.phase}</span>
                    <span
                      className={cn(
                        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                        p.status === "completed"
                          ? "bg-green-500/20 text-green-700 dark:text-green-400"
                          : "bg-destructive/20 text-destructive",
                      )}
                    >
                      {p.status}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {p.files_written.length}f · {p.message_count}m · {p.duration_s}s
                    </span>
                  </summary>
                  <div className="mt-2 space-y-2">
                    {p.error && (
                      <div className="text-xs text-destructive">{p.error}</div>
                    )}
                    {p.final_summary && (
                      <div>
                        <div className="text-xs font-medium">summary</div>
                        <pre className="whitespace-pre-wrap text-xs text-muted-foreground max-h-48 overflow-auto">
                          {p.final_summary}
                        </pre>
                      </div>
                    )}
                    {p.files_written.length > 0 && (
                      <div>
                        <div className="text-xs font-medium">files written</div>
                        <ul className="text-xs font-mono text-muted-foreground">
                          {p.files_written.map((f, j) => (
                            <li key={j}>{f}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {Object.keys(p.tool_counts).length > 0 && (
                      <div className="text-xs">
                        <span className="font-medium">tools:</span>{" "}
                        <span className="text-muted-foreground">
                          {Object.entries(p.tool_counts)
                            .map(([name, count]) => `${name}×${count}`)
                            .join(", ")}
                        </span>
                      </div>
                    )}
                    {p.shell_runs.length > 0 && (
                      <div>
                        <div className="text-xs font-medium">shell runs (last {p.shell_runs.length})</div>
                        <ul className="space-y-1">
                          {p.shell_runs.map((r, j) => (
                            <li key={j} className="text-xs">
                              <span className="font-mono">{(r.cmd ?? []).join(" ")}</span>{" "}
                              <span
                                className={cn(
                                  "inline-flex items-center rounded-full px-1.5 py-0.5 text-xs",
                                  r.exit_code === 0
                                    ? "bg-green-500/20 text-green-700 dark:text-green-400"
                                    : "bg-destructive/20 text-destructive",
                                )}
                              >
                                exit {r.exit_code}
                              </span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                </details>
              ))}
            </CardContent>
          </Card>
        )}

        {bootstrapLog.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Bootstrap</CardTitle>
              <CardDescription>
                Real commands run against the project workspace on disk.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {bootstrapLog.map((s, i) => (
                <details key={i} className="border-l-2 border-border pl-4">
                  <summary className="cursor-pointer">
                    <span className="font-mono text-xs">
                      {s.cmd.join(" ")}
                    </span>{" "}
                    <span
                      className={cn(
                        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                        s.exit_code === 0
                          ? "bg-green-500/20 text-green-700 dark:text-green-400"
                          : "bg-destructive/20 text-destructive",
                      )}
                    >
                      exit {s.exit_code}
                    </span>
                  </summary>
                  {s.stdout && (
                    <div className="mt-2">
                      <div className="text-xs font-medium">stdout</div>
                      <pre className="whitespace-pre-wrap text-xs text-muted-foreground max-h-48 overflow-auto">
                        {s.stdout}
                      </pre>
                    </div>
                  )}
                  {s.stderr && (
                    <div className="mt-2">
                      <div className="text-xs font-medium">stderr</div>
                      <pre className="whitespace-pre-wrap text-xs text-muted-foreground max-h-48 overflow-auto">
                        {s.stderr}
                      </pre>
                    </div>
                  )}
                </details>
              ))}
            </CardContent>
          </Card>
        )}

        {research.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Live docs (Context7)</CardTitle>
              <CardDescription>
                {research.length} live doc fetches — used to override stale training data.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {research.map((r, i) => (
                <details key={i} className="border-l-2 border-border pl-4">
                  <summary className="cursor-pointer">
                    <span className="font-semibold">{r.library}</span>{" "}
                    <span className="font-mono text-xs text-muted-foreground">
                      {r.library_id}
                    </span>
                    <span className="text-muted-foreground"> — {r.query}</span>
                  </summary>
                  <pre className="mt-2 whitespace-pre-wrap text-xs text-muted-foreground max-h-64 overflow-auto">
                    {r.docs}
                  </pre>
                </details>
              ))}
            </CardContent>
          </Card>
        )}

        {plan && (
          <Card>
            <CardHeader>
              <CardTitle>Implementation Plan</CardTitle>
              <CardDescription>
                {plan.phases.length} ordered phases — each independently verifiable.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6 text-sm">
              {plan.phases.map((ph, i) => (
                <section key={i} className="space-y-2 border-l-2 border-border pl-4">
                  <div className="space-y-1">
                    <span className="text-xs font-mono text-muted-foreground">
                      #{i + 1}
                    </span>
                    <h3 className="font-semibold">{ph.name}</h3>
                  </div>
                  <p className="text-muted-foreground">{ph.goal}</p>
                  {ph.dependencies.length > 0 && (
                    <p className="text-xs text-muted-foreground">
                      Depends on: {ph.dependencies.join(", ")}
                    </p>
                  )}
                  {ph.files.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-xs font-medium">Files</div>
                      <ul className="space-y-2">
                        {ph.files.map((f, j) => (
                          <li key={j} className="space-y-0.5">
                            <code className="text-xs">{f.path}</code>
                            <div className="text-xs text-muted-foreground">
                              {f.purpose}
                            </div>
                            {f.key_contents.length > 0 && (
                              <div className="text-xs text-muted-foreground">
                                Contains: {f.key_contents.join(", ")}
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {ph.verification.length > 0 && (
                    <BulletSection
                      title="Verification"
                      items={ph.verification}
                      inline
                    />
                  )}
                </section>
              ))}
              {plan.notes && (
                <section className="pt-2 border-t border-border">
                  <Section title="Notes" body={plan.notes} />
                </section>
              )}
            </CardContent>
          </Card>
        )}

        {reviews.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Critic reviews</CardTitle>
              <CardDescription>
                Quality gate: must reach score ≥9 and approved.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6 text-sm">
              {reviews.map((r, i) => (
                <section key={i} className="space-y-2 border-l-2 border-border pl-4">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono text-muted-foreground">
                      rev {i + 1}
                    </span>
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
                  {r.strengths.length > 0 && (
                    <BulletSection title="Strengths" items={r.strengths} inline />
                  )}
                  {r.weaknesses.length > 0 && (
                    <BulletSection title="Weaknesses" items={r.weaknesses} inline />
                  )}
                  {r.decision_conflicts.length > 0 && (
                    <BulletSection title="Decision conflicts" items={r.decision_conflicts} inline />
                  )}
                  {r.missing_decisions.length > 0 && (
                    <BulletSection title="Missing decisions" items={r.missing_decisions} inline />
                  )}
                  {r.required_revisions.length > 0 && (
                    <BulletSection title="Required revisions" items={r.required_revisions} inline />
                  )}
                </section>
              ))}
            </CardContent>
          </Card>
        )}

        {upgradeHistory.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Upgrades</CardTitle>
              <CardDescription>
                {upgradeHistory.filter((h) => h.status === "completed").length} completed
                {upgradeHistory.filter((h) => h.status === "skipped").length > 0 &&
                  ` · ${upgradeHistory.filter((h) => h.status === "skipped").length} skipped`}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {upgradeHistory.map((h, i) => (
                <div key={i} className="flex items-center gap-2">
                  <span
                    className={cn(
                      "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
                      h.status === "completed"
                        ? "bg-green-500/20 text-green-700 dark:text-green-400"
                        : h.status === "skipped"
                        ? "bg-muted text-muted-foreground"
                        : "bg-destructive/20 text-destructive",
                    )}
                  >
                    {h.status}
                  </span>
                  <span className="font-medium">{h.feature_name}</span>
                </div>
              ))}
            </CardContent>
          </Card>
        )}

        {setupDocs && (
          <Card>
            <CardHeader>
              <CardTitle>Setup Docs</CardTitle>
              <CardDescription>
                {setupDocs.files_written.length > 0
                  ? `Written to workspace: ${setupDocs.files_written.join(", ")}`
                  : "Generated by Docs Writer"}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6 text-sm">
              <section className="space-y-2">
                <h3 className="font-semibold">README.md</h3>
                <pre className="bg-muted rounded-md p-4 text-xs overflow-x-auto whitespace-pre-wrap font-mono max-h-96 overflow-y-auto">
                  {setupDocs.readme}
                </pre>
              </section>
              {setupDocs.docker_compose && (
                <section className="space-y-2">
                  <h3 className="font-semibold">docker-compose.yml</h3>
                  <pre className="bg-muted rounded-md p-4 text-xs overflow-x-auto whitespace-pre-wrap font-mono">
                    {setupDocs.docker_compose}
                  </pre>
                </section>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </main>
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

function BulletSection({
  title,
  items,
  inline = false,
}: {
  title: string;
  items: string[];
  inline?: boolean;
}) {
  return (
    <section className={inline ? "space-y-1" : "space-y-1"}>
      <h3 className={inline ? "font-medium" : "font-semibold"}>{title}</h3>
      <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
        {items.map((it, i) => (
          <li key={i}>{it}</li>
        ))}
      </ul>
    </section>
  );
}

function StateBadge({ state }: { state: NodeState }) {
  const styles: Record<NodeState, string> = {
    pending: "bg-muted text-muted-foreground",
    running: "bg-primary/20 text-primary animate-pulse",
    done: "bg-green-500/20 text-green-700 dark:text-green-400",
    failed: "bg-destructive/20 text-destructive",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        styles[state],
      )}
    >
      {state}
    </span>
  );
}
