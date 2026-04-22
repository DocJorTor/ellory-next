"use client";

import { useRef, useState } from "react";
import { streamGenerate } from "@/lib/sse";
import type { RefinedIdea } from "@/lib/api";
import { Button } from "@/components/ui/button";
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

type TimelineNode = {
  name: string;
  state: NodeState;
  startedAt: number;
  finishedAt?: number;
};

const PIPELINE_NODES: string[] = ["ceo"];

export default function Home() {
  const [idea, setIdea] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refined, setRefined] = useState<RefinedIdea | null>(null);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [timeline, setTimeline] = useState<TimelineNode[]>([]);
  const abortRef = useRef<AbortController | null>(null);

  function markNode(name: string, state: NodeState) {
    setTimeline((prev) => {
      const existing = prev.find((t) => t.name === name);
      const now = performance.now();
      if (existing) {
        return prev.map((t) =>
          t.name === name
            ? { ...t, state, finishedAt: state === "running" ? t.finishedAt : now }
            : t,
        );
      }
      return [...prev, { name, state, startedAt: now, finishedAt: state === "running" ? undefined : now }];
    });
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setRefined(null);
    setProjectId(null);
    setTimeline(
      PIPELINE_NODES.map((n) => ({
        name: n,
        state: "pending" as NodeState,
        startedAt: 0,
      })),
    );
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      for await (const ev of streamGenerate(idea, controller.signal)) {
        const payload = JSON.parse(ev.data) as Record<string, unknown>;
        switch (ev.event) {
          case "project": {
            setProjectId(payload.project_id as string);
            PIPELINE_NODES.forEach((n) => markNode(n, "running"));
            break;
          }
          case "node_update": {
            const node = payload.node as string;
            const updates = payload.updates as Record<string, unknown>;
            markNode(node, "done");
            if (updates.refined_idea) {
              setRefined(updates.refined_idea as RefinedIdea);
            }
            break;
          }
          case "done": {
            const r = payload.refined_idea as RefinedIdea | undefined;
            if (r) setRefined(r);
            break;
          }
          case "error": {
            const msg = (payload.error as string) ?? "unknown error";
            setError(msg);
            PIPELINE_NODES.forEach((n) => markNode(n, "failed"));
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

  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto max-w-3xl px-6 py-16 space-y-10">
        <header className="space-y-2">
          <h1 className="text-4xl font-bold tracking-tight">Ellory</h1>
          <p className="text-muted-foreground">
            Submit a product idea. The CEO will refine it.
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

        {timeline.length > 0 && (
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
                  <li
                    key={t.name}
                    className="flex items-center justify-between text-sm"
                  >
                    <span className="font-mono">{t.name}</span>
                    <StateBadge state={t.state} />
                  </li>
                ))}
              </ul>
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
              <section className="space-y-1">
                <h3 className="font-semibold">Target audience</h3>
                <p className="text-muted-foreground">{refined.target_audience}</p>
              </section>
              <section className="space-y-1">
                <h3 className="font-semibold">Core problem</h3>
                <p className="text-muted-foreground">{refined.core_problem}</p>
              </section>
              <section className="space-y-1">
                <h3 className="font-semibold">Scope</h3>
                <p className="text-muted-foreground">{refined.scope}</p>
              </section>
              <section className="space-y-1">
                <h3 className="font-semibold">Key risks</h3>
                <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
                  {refined.key_risks.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </section>
              <section className="space-y-1">
                <h3 className="font-semibold">Improvements</h3>
                <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
                  {refined.improvements.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </section>
            </CardContent>
          </Card>
        )}
      </div>
    </main>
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
