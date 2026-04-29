"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { listProjects, type ProjectSummary } from "@/lib/api";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { cn } from "@/lib/utils";

const STATUS_STYLES: Record<ProjectSummary["status"], string> = {
  created: "bg-muted text-muted-foreground",
  running: "bg-amber-500/20 text-amber-700 dark:text-amber-400",
  completed: "bg-green-500/20 text-green-700 dark:text-green-400",
  failed: "bg-destructive/20 text-destructive",
};

const STATUS_LABELS: Record<ProjectSummary["status"], string> = {
  created: "created",
  running: "needs input",
  completed: "completed",
  failed: "failed",
};

function StatusBadge({ status }: { status: ProjectSummary["status"] }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        STATUS_STYLES[status],
      )}
    >
      {STATUS_LABELS[status]}
    </span>
  );
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

export default function ProjectsPage() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listProjects()
      .then(setProjects)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load projects"));
  }, []);

  return (
    <main className="min-h-screen bg-background text-foreground">
      <nav className="border-b border-border bg-background sticky top-0 z-10">
        <div className="mx-auto max-w-3xl px-6 h-12 flex items-center justify-between">
          <Link href="/" className="text-sm text-muted-foreground hover:text-foreground transition-colors">
            ← Ellory
          </Link>
          <span className="font-semibold text-sm">Projects</span>
        </div>
      </nav>
      <div className="mx-auto max-w-3xl px-6 py-12 space-y-8">
        <header className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Projects</h1>
            <p className="text-sm text-muted-foreground mt-1">
              All generated projects, most recent first.
            </p>
          </div>
          <Link
            href="/"
            className="text-sm font-medium text-primary hover:underline"
          >
            + New project
          </Link>
        </header>

        {error && (
          <Card className="border-destructive">
            <CardContent className="pt-6 text-sm text-destructive">{error}</CardContent>
          </Card>
        )}

        {projects === null && !error && (
          <p className="text-muted-foreground text-sm">Loading…</p>
        )}

        {projects !== null && projects.length === 0 && (
          <Card>
            <CardContent className="pt-6 text-sm text-muted-foreground">
              No projects yet.{" "}
              <Link href="/" className="text-primary hover:underline">
                Generate your first one →
              </Link>
            </CardContent>
          </Card>
        )}

        {projects !== null && projects.length > 0 && (
          <ul className="space-y-3">
            {projects.map((p) => (
              <li key={p.id}>
                <Link href={`/projects/${p.id}`} className="block group">
                  <Card className="transition-colors group-hover:border-primary/50">
                    <CardHeader className="pb-2">
                      <div className="flex items-start justify-between gap-4">
                        <CardTitle className="text-base leading-snug">
                          {p.title}
                        </CardTitle>
                        <StatusBadge status={p.status} />
                      </div>
                      <CardDescription className="line-clamp-2 text-xs">
                        {p.raw_idea}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="pt-0">
                      <p className="text-xs text-muted-foreground font-mono">
                        {p.id.slice(0, 8)} · {formatDate(p.created_at)}
                      </p>
                    </CardContent>
                  </Card>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
