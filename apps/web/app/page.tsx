"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  type RefinedIdea,
  type Decision,
  type ResearchNote,
  type ArchitectureProposal,
  type CriticReview,
  type ImplementationPlan,
  type DesignBrief,
  type BootstrapStep,
  type TestLogEntry,
  type BuildPhase,
  type FixerPass,
  type CodeReviewEntry,
  type SetupDocs,
  type CheckpointPayload,
} from "@/lib/api";
import { streamGenerate, streamCheckpoint } from "@/lib/sse";

type AgentId =
  | "user"
  | "ceo"
  | "decision_engine"
  | "researcher"
  | "architect"
  | "critic"
  | "planner"
  | "github_setup"
  | "stack_researcher"
  | "design_director"
  | "stack_bootstrapper"
  | "test_writer"
  | "agentic_builder"
  | "consistency_fixer"
  | "code_reviewer"
  | "docs_writer"
  | "product_manager"
  | "feature_test_writer"
  | "feature_builder"
  | "github"
  | "system";

type AgentPersona = {
  name: string;
  role: string;
  initials: string;
  color: string;
};

const PERSONAS: Record<AgentId, AgentPersona> = {
  user: { name: "You", role: "Founder", initials: "U", color: "bg-violet-500" },
  ceo: { name: "Ellory", role: "CEO", initials: "El", color: "bg-blue-600" },
  decision_engine: { name: "CTO", role: "CTO", initials: "CT", color: "bg-cyan-600" },
  researcher: { name: "Research Lead", role: "Research Lead", initials: "RL", color: "bg-teal-600" },
  architect: { name: "Lead Architect", role: "Lead Architect", initials: "LA", color: "bg-orange-500" },
  critic: { name: "Principal Eng", role: "Principal Eng", initials: "PE", color: "bg-rose-600" },
  planner: { name: "Eng Manager", role: "Eng Manager", initials: "EM", color: "bg-amber-500" },
  stack_researcher: { name: "Research Lead", role: "Research Lead", initials: "RL", color: "bg-teal-600" },
  design_director: { name: "Design Lead", role: "Design Lead", initials: "DL", color: "bg-pink-500" },
  stack_bootstrapper: { name: "DevOps", role: "DevOps", initials: "DO", color: "bg-slate-500" },
  test_writer: { name: "QA Lead", role: "QA Lead", initials: "QA", color: "bg-lime-600" },
  agentic_builder: { name: "Senior Engineer", role: "Senior Engineer", initials: "SE", color: "bg-indigo-600" },
  consistency_fixer: { name: "CI/CD", role: "CI/CD", initials: "CI", color: "bg-zinc-500" },
  code_reviewer: { name: "Staff Engineer", role: "Staff Engineer", initials: "St", color: "bg-purple-600" },
  docs_writer: { name: "Tech Writer", role: "Tech Writer", initials: "TW", color: "bg-emerald-600" },
  product_manager: { name: "Product Manager", role: "Product Manager", initials: "PM", color: "bg-yellow-600" },
  feature_test_writer: { name: "QA Lead", role: "QA Lead", initials: "QA", color: "bg-lime-600" },
  feature_builder: { name: "Senior Engineer", role: "Senior Engineer", initials: "SE", color: "bg-indigo-600" },
  github_setup: { name: "GitHub", role: "Version Control", initials: "GH", color: "bg-gray-800" },
  github: { name: "GitHub", role: "Version Control", initials: "GH", color: "bg-gray-800" },
  system: { name: "Ellory", role: "", initials: "E", color: "bg-gray-500" },
};

type MsgText = { type: "text"; text: string };
type MsgRefinedIdea = { type: "refined_idea"; data: RefinedIdea };
type MsgDecision = { type: "decision"; data: Decision; index: number };
type MsgResearch = { type: "research"; notes: ResearchNote[] };
type MsgArchitecture = { type: "architecture"; data: ArchitectureProposal; revision: number };
type MsgCriticReview = { type: "critic_review"; data: CriticReview; revision: number };
type MsgPlan = { type: "plan"; data: ImplementationPlan };
type MsgDesignBrief = { type: "design_brief"; data: DesignBrief };
type MsgBootstrap = { type: "bootstrap"; steps: BootstrapStep[] };
type MsgTestLog = { type: "test_log"; entry: TestLogEntry };
type MsgBuildPhases = { type: "build_phases"; phases: BuildPhase[] };
type MsgFixer = { type: "fixer"; passes: FixerPass[] };
type MsgCodeReview = { type: "code_review"; data: CodeReviewEntry };
type MsgSetupDocs = { type: "setup_docs"; data: SetupDocs };
type MsgCheckpoint = { type: "checkpoint"; data: CheckpointPayload };
type MsgUpgrade = { type: "upgrade"; feature: string; summary: string };
type MsgGitHubRepo = { type: "github_repo"; repo_url: string; project_url: string };
type MsgGitCommit = { type: "git_commit"; sha: string; message: string; url: string };
type MsgTyping = { type: "typing" };

type MessageContent =
  | MsgText
  | MsgRefinedIdea
  | MsgDecision
  | MsgResearch
  | MsgArchitecture
  | MsgCriticReview
  | MsgPlan
  | MsgDesignBrief
  | MsgBootstrap
  | MsgTestLog
  | MsgBuildPhases
  | MsgFixer
  | MsgCodeReview
  | MsgSetupDocs
  | MsgCheckpoint
  | MsgUpgrade
  | MsgGitHubRepo
  | MsgGitCommit
  | MsgTyping;

type ChatMessage = {
  id: string;
  agentId: AgentId;
  content: MessageContent;
  ts: number;
};

function formatTime(ts: number) {
  return new Date(ts).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function RefinedIdeaContent({ data }: { data: RefinedIdea }) {
  return (
    <div className="space-y-1 text-sm">
      <p>I&apos;ve refined the idea. Here&apos;s what we&apos;re building:</p>
      <p className="font-semibold mt-2">{data.title}</p>
      <p>{data.core_problem}</p>
      <p className="mt-1"><span className="font-medium">Audience:</span> {data.target_audience}</p>
      <p><span className="font-medium">Scope:</span> {data.scope}</p>
      {data.key_risks.length > 0 && (
        <p className="text-muted-foreground text-xs">Risks: {data.key_risks.join(", ")}</p>
      )}
    </div>
  );
}

function DecisionContent({ data, index }: { data: Decision; index: number }) {
  return (
    <div className="space-y-1 text-sm">
      <p className="font-medium">Decision #{index}: {data.question}?</p>
      <p>→ Chose <span className="font-semibold">{data.chosen}</span></p>
      <p className="text-muted-foreground">{data.rationale}</p>
      {data.tradeoffs.length > 0 && (
        <p className="text-xs text-muted-foreground">Tradeoffs: {data.tradeoffs.join(", ")}</p>
      )}
    </div>
  );
}

function ResearchContent({ notes }: { notes: ResearchNote[] }) {
  return (
    <p className="text-sm">
      Pulled fresh documentation for {notes.length} {notes.length === 1 ? "library" : "libraries"}: {notes.map((n) => n.library).join(", ")}
    </p>
  );
}

function ArchitectureContent({ data, revision }: { data: ArchitectureProposal; revision: number }) {
  return (
    <div className="space-y-2 text-sm">
      <p className="font-medium">Architecture proposal (revision {revision}):</p>
      <p>{data.summary}</p>
      <details className="mt-1">
        <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Components &amp; data model</summary>
        <div className="mt-2 space-y-3 pl-2 border-l border-border">
          <div>
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-1">Components</p>
            <ul className="space-y-1">
              {data.components.map((c, i) => (
                <li key={i} className="text-xs"><span className="font-medium">{c.name}</span> — {c.responsibility}</li>
              ))}
            </ul>
          </div>
          <div>
            <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-1">Data model</p>
            <p className="text-xs">{data.data_model.map((e) => e.name).join(", ")}</p>
          </div>
        </div>
      </details>
    </div>
  );
}

function CriticReviewContent({ data, revision }: { data: CriticReview; revision: number }) {
  const scoreColor =
    data.score >= 8
      ? "bg-green-500/20 text-green-700 dark:text-green-400"
      : data.score >= 5
      ? "bg-amber-500/20 text-amber-700 dark:text-amber-400"
      : "bg-red-500/20 text-red-700 dark:text-red-400";
  return (
    <div className="space-y-2 text-sm">
      <div className="flex items-center gap-2">
        <span className={cn("inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold", scoreColor)}>{data.score}/10</span>
        <span className="text-xs text-muted-foreground">revision {revision}</span>
      </div>
      {data.approved ? (
        <p className="font-medium">Architecture approved ✓</p>
      ) : (
        <div className="space-y-2">
          {data.weaknesses.length > 0 && (
            <div>
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Weaknesses</p>
              <ul className="mt-1 space-y-0.5">
                {data.weaknesses.map((w, i) => <li key={i} className="text-xs">• {w}</li>)}
              </ul>
            </div>
          )}
          {data.required_revisions.length > 0 && (
            <div>
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Required revisions</p>
              <ul className="mt-1 space-y-0.5">
                {data.required_revisions.map((r, i) => <li key={i} className="text-xs">• {r}</li>)}
              </ul>
            </div>
          )}
          <p className="text-muted-foreground text-xs">@Lead Architect please address the above</p>
        </div>
      )}
    </div>
  );
}

function PlanContent({ data }: { data: ImplementationPlan }) {
  const phaseNames = data.phases.map((p) => p.name).join(", ");
  return (
    <div className="space-y-1 text-sm">
      <p>Implementation plan ready:</p>
      <p>MVP: {data.phases.length} {data.phases.length === 1 ? "phase" : "phases"} → {phaseNames}</p>
      {data.upgrade_roadmap.length > 0 && (
        <p className="text-muted-foreground text-xs">Upgrade roadmap: {data.upgrade_roadmap.map((f) => f.feature_name).join(", ")}</p>
      )}
    </div>
  );
}

function DesignBriefContent({ data }: { data: DesignBrief }) {
  return (
    <div className="space-y-1 text-sm">
      <p>{data.direction_summary}</p>
      {data.required_shadcn_components.length > 0 && (
        <p className="text-xs">
          Installing:{" "}
          {data.required_shadcn_components.map((c, i) => (
            <span key={i}>
              <code className="text-xs bg-muted px-1 rounded">{c}</code>
              {i < data.required_shadcn_components.length - 1 ? " " : ""}
            </span>
          ))}
        </p>
      )}
    </div>
  );
}

function BootstrapContent({ steps }: { steps: BootstrapStep[] }) {
  return (
    <div className="text-sm space-y-1">
      <p>Scaffolded the workspace. {steps.length} {steps.length === 1 ? "step" : "steps"} completed.</p>
      <details>
        <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">View steps</summary>
        <div className="mt-2 space-y-1 pl-2 border-l border-border">
          {steps.map((s, i) => (
            <div key={i} className="text-xs">
              <span className="font-medium">{s.step}</span> — <code className="bg-muted px-1 rounded">{s.cmd.join(" ")}</code> exit {s.exit_code}
            </div>
          ))}
        </div>
      </details>
    </div>
  );
}

function TestLogContent({ entry }: { entry: TestLogEntry }) {
  return (
    <div className="text-sm space-y-1">
      <p>Written {entry.files_written.length} test file{entry.files_written.length !== 1 ? "s" : ""} covering the core business logic:</p>
      <ul className="space-y-0.5">
        {entry.files_written.map((f, i) => (
          <li key={i} className="text-xs font-mono text-muted-foreground">• {f}</li>
        ))}
      </ul>
    </div>
  );
}

function BuildPhasesContent({ phases }: { phases: BuildPhase[] }) {
  const totalFiles = phases.reduce((acc, p) => acc + p.files_written.length, 0);
  return (
    <div className="text-sm space-y-1">
      <details>
        <summary className="cursor-pointer font-medium">
          Built the MVP in {phases.length} {phases.length === 1 ? "phase" : "phases"} — {totalFiles} files written total
        </summary>
        <div className="mt-2 space-y-2 pl-2 border-l border-border">
          {phases.map((p, i) => (
            <div key={i} className="text-xs">
              <p className="font-medium">{p.phase} ({p.files_written.length}f, {p.message_count}s, {p.duration_s.toFixed(1)}s)</p>
              {p.files_written.length > 0 && (
                <ul className="mt-0.5 space-y-0.5">
                  {p.files_written.map((f, j) => <li key={j} className="font-mono text-muted-foreground">• {f}</li>)}
                </ul>
              )}
            </div>
          ))}
        </div>
      </details>
    </div>
  );
}

function FixerContent({ passes }: { passes: FixerPass[] }) {
  if (passes.length === 0) return <p className="text-sm">No fixer passes.</p>;
  const last = passes[passes.length - 1]!;
  const allClean = passes.length === 1 && last.status === "clean";
  if (allClean) {
    return <p className="text-sm">All clean — tsc ✓  lint ✓  tests ✓  build ✓</p>;
  }
  const hasIssues = passes.some(
    (p) => !p.typecheck_passing || !p.lint_passing || !p.tests_passing || !p.build_passing,
  );
  return (
    <div className="text-sm space-y-1">
      <p>
        {passes.length} {passes.length === 1 ? "pass" : "passes"} — final: tsc {last.typecheck_passing ? "✓" : "✗"}  lint {last.lint_passing ? "✓" : "✗"}  tests {last.tests_passing ? "✓" : "✗"}  build {last.build_passing ? "✓" : "✗"}
      </p>
      {hasIssues && (
        <details>
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Details</summary>
          <div className="mt-2 space-y-1 pl-2 border-l border-border">
            {passes.map((p, i) => (
              <div key={i} className="text-xs">
                Pass {p.pass}: {p.status} — tsc {p.typecheck_passing ? "✓" : "✗"} lint {p.lint_passing ? "✓" : "✗"} tests {p.tests_passing ? "✓" : "✗"} build {p.build_passing ? "✓" : "✗"}
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

function CodeReviewContent({ data }: { data: CodeReviewEntry }) {
  return (
    <div className="space-y-2 text-sm">
      <p className="font-medium">{data.score}/10 — {data.approved ? "Approved ✓" : "Revision required"}</p>
      <p className="text-muted-foreground text-sm">{data.summary}</p>
      {data.security_concerns.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Security concerns</p>
          <ul className="mt-1 space-y-0.5">{data.security_concerns.map((c, i) => <li key={i} className="text-xs">• {c}</li>)}</ul>
        </div>
      )}
      {data.startup_blockers.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Startup blockers</p>
          <ul className="mt-1 space-y-0.5">{data.startup_blockers.map((c, i) => <li key={i} className="text-xs">• {c}</li>)}</ul>
        </div>
      )}
      {data.required_fixes.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Required fixes</p>
          <ul className="mt-1 space-y-0.5">{data.required_fixes.map((c, i) => <li key={i} className="text-xs">• {c}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

function SetupDocsContent({ data }: { data: SetupDocs }) {
  return (
    <div className="space-y-1 text-sm">
      <p>README and docker-compose written to workspace.</p>
      {data.readme && (
        <details>
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">View README</summary>
          <pre className="mt-2 text-xs font-mono bg-muted p-2 rounded overflow-y-auto max-h-64 whitespace-pre-wrap">{data.readme}</pre>
        </details>
      )}
    </div>
  );
}

type CheckpointProps = {
  data: CheckpointPayload;
  onBuild: (featureName: string, description?: string) => void;
  onStop: () => void;
};

function CheckpointContent({ data, onBuild, onStop }: CheckpointProps) {
  const [customName, setCustomName] = useState("");
  const [customDesc, setCustomDesc] = useState("");

  return (
    <div className="space-y-3 text-sm">
      <p className="font-medium">MVP is live! Choose what to build next:</p>
      {data.eligible_features.length > 0 && (
        <div className="space-y-2">
          {data.eligible_features.map((f, i) => {
            const complexityColor =
              f.complexity === "low"
                ? "bg-green-500/20 text-green-700 dark:text-green-400"
                : f.complexity === "medium"
                ? "bg-amber-500/20 text-amber-700 dark:text-amber-400"
                : "bg-red-500/20 text-red-700 dark:text-red-400";
            return (
              <div key={i} className="border border-border rounded-md p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-sm">{f.feature_name}</span>
                  <span className={cn("inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium", complexityColor)}>{f.complexity}</span>
                </div>
                <p className="text-xs text-muted-foreground">{f.description}</p>
                <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => onBuild(f.feature_name)}>Build</Button>
              </div>
            );
          })}
        </div>
      )}
      {data.completed.length > 0 && (
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground uppercase tracking-wide font-medium">Completed</p>
          {data.completed.map((f, i) => (
            <p key={i} className="text-xs text-muted-foreground">✓ {f.feature_name}</p>
          ))}
        </div>
      )}
      <div className="border border-border rounded-md p-3 space-y-2">
        <p className="text-xs font-medium">Custom feature</p>
        <div className="space-y-1">
          <Label className="text-xs">Name</Label>
          <Input className="h-7 text-xs" value={customName} onChange={(e) => setCustomName(e.target.value)} placeholder="Feature name" />
        </div>
        <div className="space-y-1">
          <Label className="text-xs">Description (optional)</Label>
          <Input className="h-7 text-xs" value={customDesc} onChange={(e) => setCustomDesc(e.target.value)} placeholder="What should it do?" />
        </div>
        <Button
          size="sm"
          variant="outline"
          className="h-7 text-xs"
          disabled={!customName.trim()}
          onClick={() => {
            if (customName.trim()) onBuild(customName.trim(), customDesc.trim() || undefined);
          }}
        >
          Build custom
        </Button>
      </div>
      <Button size="sm" variant="ghost" className="h-7 text-xs text-muted-foreground" onClick={onStop}>Stop here</Button>
    </div>
  );
}

function UpgradeContent({ feature, summary }: { feature: string; summary: string }) {
  return (
    <p className="text-sm">
      <span className="font-semibold">{feature}</span> shipped! {summary.slice(0, 200)}
    </p>
  );
}

function GitHubRepoContent({ repo_url, project_url }: { repo_url: string; project_url: string }) {
  return (
    <div className="text-sm flex flex-wrap items-center gap-3">
      <span>Repository created.</span>
      <a href={repo_url} target="_blank" rel="noreferrer" className="text-primary hover:underline font-mono text-xs">
        {repo_url.replace("https://github.com/", "")} ↗
      </a>
      {project_url && (
        <a href={project_url} target="_blank" rel="noreferrer" className="text-primary hover:underline text-xs">
          Project board ↗
        </a>
      )}
    </div>
  );
}

function GitCommitContent({ sha, message, url }: { sha: string; message: string; url: string }) {
  return (
    <p className="text-xs font-mono text-muted-foreground flex items-center gap-2">
      <span className="text-green-600">↑</span>
      <span className="text-foreground">{message}</span>
      {sha && url ? (
        <a href={url} target="_blank" rel="noreferrer" className="text-primary hover:underline ml-auto">
          {sha}
        </a>
      ) : sha ? (
        <span className="ml-auto opacity-60">{sha}</span>
      ) : null}
    </p>
  );
}

function TypingIndicator() {
  return (
    <div className="flex items-center gap-1 py-1">
      {([0, 150, 300] as const).map((delay, i) => (
        <div
          key={i}
          className="w-2 h-2 rounded-full bg-muted-foreground animate-bounce"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </div>
  );
}

function MessageContentRenderer({
  content,
  onBuild,
  onStop,
}: {
  content: MessageContent;
  onBuild?: (featureName: string, description?: string) => void;
  onStop?: () => void;
}) {
  switch (content.type) {
    case "text":
      return <p className="text-sm whitespace-pre-wrap">{content.text}</p>;
    case "refined_idea":
      return <RefinedIdeaContent data={content.data} />;
    case "decision":
      return <DecisionContent data={content.data} index={content.index} />;
    case "research":
      return <ResearchContent notes={content.notes} />;
    case "architecture":
      return <ArchitectureContent data={content.data} revision={content.revision} />;
    case "critic_review":
      return <CriticReviewContent data={content.data} revision={content.revision} />;
    case "plan":
      return <PlanContent data={content.data} />;
    case "design_brief":
      return <DesignBriefContent data={content.data} />;
    case "bootstrap":
      return <BootstrapContent steps={content.steps} />;
    case "test_log":
      return <TestLogContent entry={content.entry} />;
    case "build_phases":
      return <BuildPhasesContent phases={content.phases} />;
    case "fixer":
      return <FixerContent passes={content.passes} />;
    case "code_review":
      return <CodeReviewContent data={content.data} />;
    case "setup_docs":
      return <SetupDocsContent data={content.data} />;
    case "checkpoint":
      if (onBuild && onStop) {
        return <CheckpointContent data={content.data} onBuild={onBuild} onStop={onStop} />;
      }
      return <p className="text-sm text-muted-foreground">MVP checkpoint</p>;
    case "upgrade":
      return <UpgradeContent feature={content.feature} summary={content.summary} />;
    case "github_repo":
      return <GitHubRepoContent repo_url={content.repo_url} project_url={content.project_url} />;
    case "git_commit":
      return <GitCommitContent sha={content.sha} message={content.message} url={content.url} />;
    case "typing":
      return <TypingIndicator />;
    default:
      return null;
  }
}

type MessageBubbleProps = {
  message: ChatMessage;
  showAvatar: boolean;
  onBuild?: (featureName: string, description?: string) => void;
  onStop?: () => void;
};

function MessageBubble({ message, showAvatar, onBuild, onStop }: MessageBubbleProps) {
  const persona = PERSONAS[message.agentId];
  return (
    <div className="group flex gap-3 px-4 py-1 hover:bg-muted/40 rounded-md">
      <div className="w-8 flex-shrink-0">
        {showAvatar && (
          <div className={cn("w-8 h-8 rounded-md flex items-center justify-center text-white text-xs font-bold", persona.color)}>
            {persona.initials}
          </div>
        )}
      </div>
      <div className="flex-1 min-w-0">
        {showAvatar && (
          <div className="flex items-baseline gap-2 mb-0.5">
            <span className="text-sm font-semibold">{persona.name}</span>
            {persona.role && <span className="text-xs text-muted-foreground">{persona.role}</span>}
            <span className="ml-auto text-xs text-muted-foreground">{formatTime(message.ts)}</span>
          </div>
        )}
        <MessageContentRenderer content={message.content} onBuild={onBuild} onStop={onStop} />
      </div>
    </div>
  );
}

const SIDEBAR_AGENTS: AgentId[] = [
  "ceo",
  "decision_engine",
  "researcher",
  "architect",
  "critic",
  "planner",
  "design_director",
  "stack_bootstrapper",
  "test_writer",
  "agentic_builder",
  "consistency_fixer",
  "code_reviewer",
  "docs_writer",
  "product_manager",
  "github",
];

export default function HomePage() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [idea, setIdea] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [checkpoint, setCheckpoint] = useState<CheckpointPayload | null>(null);
  const [typingAgents, setTypingAgents] = useState<Set<AgentId>>(new Set());
  const msgCounterRef = useRef(0);
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const buildPlanRef = useRef<ImplementationPlan | null>(null);
  const buildPhasesCountRef = useRef(0);
  const codeReviewCountRef = useRef(0);
  const mvpCompleteRef = useRef(false);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  function makeId(agentId: AgentId): string {
    return `${agentId}_${++msgCounterRef.current}`;
  }

  function push(agentId: AgentId, content: MessageContent) {
    setMessages((prev) => [...prev, { id: makeId(agentId), agentId, content, ts: Date.now() }]);
  }

  function setTyping(agentId: AgentId) {
    setTypingAgents((prev) => new Set([...prev, agentId]));
    setMessages((prev) => {
      const filtered = prev.filter((m) => !(m.agentId === agentId && m.content.type === "typing"));
      return [...filtered, { id: makeId(agentId), agentId, content: { type: "typing" }, ts: Date.now() }];
    });
  }

  function clearTyping(agentId: AgentId) {
    setTypingAgents((prev) => {
      const next = new Set(prev);
      next.delete(agentId);
      return next;
    });
    setMessages((prev) => prev.filter((m) => !(m.agentId === agentId && m.content.type === "typing")));
  }

  function clearAllTyping() {
    setTypingAgents(new Set());
    setMessages((prev) => prev.filter((m) => m.content.type !== "typing"));
  }

  function replaceCheckpointMsg(agentId: AgentId, newContent: MessageContent) {
    setMessages((prev) => {
      const idx = [...prev].reverse().findIndex((m) => m.agentId === agentId && m.content.type === "checkpoint");
      if (idx === -1) return prev;
      const realIdx = prev.length - 1 - idx;
      const updated = [...prev];
      updated[realIdx] = { ...updated[realIdx]!, content: newContent };
      return updated;
    });
  }

  async function handleSubmit() {
    if (!idea.trim() || streaming) return;
    setError(null);
    setStreaming(true);
    push("user", { type: "text", text: idea.trim() });
    setTyping("ceo");

    const controller = new AbortController();
    abortRef.current = controller;

    let architectIter = 0;
    let decisionCount = 0;
    buildPhasesCountRef.current = 0;
    codeReviewCountRef.current = 0;
    mvpCompleteRef.current = false;

    try {
      for await (const ev of streamGenerate(idea.trim(), controller.signal)) {
        if (ev.event === "project") {
          const parsed = JSON.parse(ev.data) as { project_id: string };
          setProjectId(parsed.project_id);
        } else if (ev.event === "node_update") {
          const parsed = JSON.parse(ev.data) as { node: string; updates: Record<string, unknown> };
          const { node, updates } = parsed;

          // Any node can produce git commits — surface them inline
          const newCommits = (updates as Record<string, unknown>).git_commits as Array<{sha: string; message: string; url: string}> | undefined;
          if (newCommits?.length) {
            for (const commit of newCommits) {
              push("github", { type: "git_commit", sha: commit.sha, message: commit.message, url: commit.url });
            }
          }

          if (node === "github_setup") {
            if (updates.github_repo_url) {
              push("github_setup", {
                type: "github_repo",
                repo_url: updates.github_repo_url as string,
                project_url: (updates.github_project_url as string) ?? "",
              });
            }
          } else if (node === "ceo") {
            clearTyping("ceo");
            push("ceo", { type: "refined_idea", data: updates.refined_idea as RefinedIdea });
            setTyping("decision_engine");
          } else if (node === "decision_engine") {
            clearTyping("decision_engine");
            const decisions = updates.decisions as Decision[];
            decisionCount++;
            push("decision_engine", { type: "decision", data: decisions[decisions.length - 1]!, index: decisionCount });
            setTyping("decision_engine");
          } else if (node === "researcher") {
            clearTyping("decision_engine");
            clearTyping("researcher");
            push("researcher", { type: "research", notes: updates.research_notes as ResearchNote[] });
            setTyping("architect");
          } else if (node === "architect") {
            clearTyping("architect");
            const proposals = updates.architecture_proposals as ArchitectureProposal[];
            architectIter++;
            push("architect", { type: "architecture", data: proposals[proposals.length - 1]!, revision: architectIter });
            setTyping("critic");
          } else if (node === "critic") {
            clearTyping("critic");
            const reviews = updates.critic_reviews as CriticReview[];
            const review = reviews[reviews.length - 1]!;
            push("critic", { type: "critic_review", data: review, revision: architectIter });
            if (!review.approved && architectIter < 3) {
              setTyping("architect");
            } else {
              setTyping("planner");
            }
          } else if (node === "planner") {
            clearTyping("planner");
            buildPlanRef.current = updates.implementation_plan as ImplementationPlan;
            push("planner", { type: "plan", data: updates.implementation_plan as ImplementationPlan });
            setTyping("stack_researcher");
          } else if (node === "stack_researcher") {
            clearTyping("stack_researcher");
            push("stack_researcher", { type: "text", text: "Deep-diving the full stack ecosystem. Ready." });
            setTyping("design_director");
          } else if (node === "design_director") {
            clearTyping("design_director");
            push("design_director", { type: "design_brief", data: updates.design_brief as DesignBrief });
            setTyping("stack_bootstrapper");
          } else if (node === "stack_bootstrapper") {
            clearTyping("stack_bootstrapper");
            push("stack_bootstrapper", { type: "bootstrap", steps: updates.bootstrap_log as BootstrapStep[] });
            setTyping("test_writer");
          } else if (node === "test_writer") {
            clearTyping("test_writer");
            const testEntries = updates.test_log as TestLogEntry[];
            push("test_writer", { type: "test_log", entry: testEntries[testEntries.length - 1]! });
            buildPhasesCountRef.current = 0;
            const plan = buildPlanRef.current;
            if (plan?.phases.length) {
              push("agentic_builder", {
                type: "text",
                text: `Starting implementation — ${plan.phases.length} phase${plan.phases.length !== 1 ? "s" : ""} planned. Beginning "${plan.phases[0]!.name}"…`,
              });
            }
            setTyping("agentic_builder");
          } else if (node === "agentic_builder") {
            clearTyping("agentic_builder");
            const newPhases = updates.build_log as BuildPhase[];
            const phase = newPhases[newPhases.length - 1]!;
            const isFixPass = phase.phase.startsWith("[code-review-fix]");
            if (isFixPass) {
              push("agentic_builder", {
                type: "text",
                text: `Applied code review feedback — ${phase.files_written.length} ${phase.files_written.length === 1 ? "file" : "files"} updated.`,
              });
              setTyping("consistency_fixer");
            } else {
              buildPhasesCountRef.current += 1;
              const phaseNum = buildPhasesCountRef.current;
              const totalPhases = buildPlanRef.current?.phases.length ?? 0;
              const isLast = totalPhases > 0 && phaseNum >= totalPhases;
              const nextPhaseName = buildPlanRef.current?.phases[phaseNum]?.name;
              const suffix = isLast
                ? ""
                : nextPhaseName
                ? ` Moving to "${nextPhaseName}"…`
                : "";
              push("agentic_builder", {
                type: "text",
                text: `Phase ${phaseNum}${totalPhases ? `/${totalPhases}` : ""} — "${phase.phase}" complete — ${phase.files_written.length} ${phase.files_written.length === 1 ? "file" : "files"} written.${suffix}`,
              });
              if (isLast) {
                setTyping("consistency_fixer");
              } else {
                setTyping("agentic_builder");
              }
            }
          } else if (node === "consistency_fixer") {
            clearTyping("agentic_builder");
            clearTyping("consistency_fixer");
            const newPasses = updates.fixer_passes as FixerPass[];
            const lastPass = newPasses[newPasses.length - 1]!;
            // Accumulate passes into existing fixer message, or create new one
            setMessages((prev) => {
              const lastFixerIdx = [...prev].reverse().findIndex(
                (m) => m.agentId === "consistency_fixer" && m.content.type === "fixer",
              );
              if (lastFixerIdx === -1) {
                return [
                  ...prev,
                  {
                    id: makeId("consistency_fixer"),
                    agentId: "consistency_fixer" as AgentId,
                    content: { type: "fixer" as const, passes: newPasses },
                    ts: Date.now(),
                  },
                ];
              }
              const realIdx = prev.length - 1 - lastFixerIdx;
              const existing = prev[realIdx]!;
              const existingPasses =
                existing.content.type === "fixer" ? existing.content.passes : [];
              const updated = [...prev];
              updated[realIdx] = {
                ...existing,
                content: { type: "fixer" as const, passes: [...existingPasses, ...newPasses] },
              };
              return updated;
            });
            const isDone =
              lastPass.status === "clean" ||
              lastPass.status === "build_remaining" ||
              lastPass.status === "diagnose_error" ||
              lastPass.status === "agent_error";
            if (isDone) {
              const dest = mvpCompleteRef.current ? "product_manager" : "code_reviewer";
              setTyping(dest);
            } else {
              setTyping("consistency_fixer");
            }
          } else if (node === "code_reviewer") {
            clearTyping("code_reviewer");
            const reviews = updates.code_reviews as CodeReviewEntry[];
            const review = reviews[reviews.length - 1]!;
            codeReviewCountRef.current += 1;
            push("code_reviewer", { type: "code_review", data: review });
            if (review.approved || codeReviewCountRef.current >= 3) {
              setTyping("docs_writer");
            } else {
              push("code_reviewer", {
                type: "text",
                text: `Score is ${review.score}/10 — not ready to ship. Sending back to Senior Engineer to address the required fixes.`,
              });
              setTyping("agentic_builder");
            }
          } else if (node === "docs_writer") {
            clearTyping("docs_writer");
            mvpCompleteRef.current = true;
            push("docs_writer", { type: "setup_docs", data: updates.setup_docs as SetupDocs });
          }
        } else if (ev.event === "checkpoint_pending") {
          const cp = JSON.parse(ev.data) as CheckpointPayload;
          clearAllTyping();
          setCheckpoint(cp);
          push("product_manager", { type: "checkpoint", data: cp });
        } else if (ev.event === "done") {
          clearAllTyping();
        } else if (ev.event === "error") {
          const parsed = JSON.parse(ev.data) as { error: string };
          clearAllTyping();
          setError(parsed.error);
        }
      }
    } catch (err) {
      if (err instanceof Error && err.name !== "AbortError") {
        clearAllTyping();
        setError(err.message);
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  async function handleCheckpoint(featureName: string | null, description?: string) {
    if (!projectId) return;
    if (featureName === null) {
      replaceCheckpointMsg("product_manager", { type: "text", text: "Wrapping up. MVP shipped!" });
      setCheckpoint(null);
      return;
    }
    replaceCheckpointMsg("product_manager", { type: "text", text: `Building **${featureName}**...` });
    setCheckpoint(null);
    setStreaming(true);
    setTyping("feature_test_writer");

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      for await (const ev of streamCheckpoint(projectId, featureName, description, controller.signal)) {
        if (ev.event === "node_update") {
          const parsed = JSON.parse(ev.data) as { node: string; updates: Record<string, unknown> };
          const { node, updates } = parsed;

          const newCommits2 = (updates as Record<string, unknown>).git_commits as Array<{sha: string; message: string; url: string}> | undefined;
          if (newCommits2?.length) {
            for (const commit of newCommits2) {
              push("github", { type: "git_commit", sha: commit.sha, message: commit.message, url: commit.url });
            }
          }

          if (node === "feature_test_writer") {
            clearTyping("feature_test_writer");
            const featureTestEntries = updates.test_log as TestLogEntry[];
            push("feature_test_writer", { type: "test_log", entry: featureTestEntries[featureTestEntries.length - 1]! });
            setTyping("feature_builder");
          } else if (node === "feature_builder") {
            clearTyping("feature_builder");
            const history = updates.upgrade_history as Array<{ feature_name: string; status: string }>;
            const histEntry = history[history.length - 1]!;
            const buildLog = updates.build_log as BuildPhase[] | undefined;
            const finalSummary = buildLog?.[buildLog.length - 1]?.final_summary ?? "";
            push("feature_builder", { type: "upgrade", feature: histEntry.feature_name, summary: finalSummary });
            setTyping("consistency_fixer");
          } else if (node === "consistency_fixer") {
            clearTyping("consistency_fixer");
            push("consistency_fixer", { type: "fixer", passes: updates.fixer_passes as FixerPass[] });
          }
        } else if (ev.event === "checkpoint_pending") {
          const cp = JSON.parse(ev.data) as CheckpointPayload;
          clearAllTyping();
          setCheckpoint(cp);
          push("product_manager", { type: "checkpoint", data: cp });
        } else if (ev.event === "done") {
          clearAllTyping();
        } else if (ev.event === "error") {
          const parsed = JSON.parse(ev.data) as { error: string };
          clearAllTyping();
          setError(parsed.error);
        }
      }
    } catch (err) {
      if (err instanceof Error && err.name !== "AbortError") {
        clearAllTyping();
        setError(err.message);
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  function handleCancel() {
    abortRef.current?.abort();
  }

  function handleReset() {
    setMessages([]);
    setIdea("");
    setError(null);
    setProjectId(null);
    setCheckpoint(null);
    setStreaming(false);
    setTypingAgents(new Set());
    msgCounterRef.current = 0;
    buildPhasesCountRef.current = 0;
    codeReviewCountRef.current = 0;
    buildPlanRef.current = null;
    mvpCompleteRef.current = false;
  }

  const hasMessages = messages.length > 0;

  return (
    <div className="h-screen overflow-hidden flex bg-background text-foreground">
      <aside className="w-60 flex-shrink-0 bg-muted/30 border-r border-border flex flex-col">
        <div className="px-4 py-4 border-b border-border">
          <p className="font-bold text-base tracking-tight">Ellory</p>
          <p className="text-xs text-muted-foreground">AI Engineering Team</p>
        </div>
        <div className="flex-1 overflow-y-auto py-3 space-y-4">
          <div className="px-3">
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1 px-1">Channels</p>
            <div className="space-y-0.5">
              <div className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-accent text-accent-foreground text-sm">
                <span className="text-muted-foreground">#</span>
                <span>project</span>
                {projectId && (
                  <span className="ml-auto text-xs font-mono text-muted-foreground truncate max-w-16">{projectId.slice(0, 8)}</span>
                )}
              </div>
              <Link
                href="/projects"
                className="flex items-center gap-1.5 px-2 py-1 rounded-md hover:bg-accent text-sm text-muted-foreground hover:text-accent-foreground transition-colors"
              >
                <span>#</span>
                <span>projects</span>
              </Link>
            </div>
          </div>
          <div className="px-3">
            <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-1 px-1">Members</p>
            <div className="space-y-0.5">
              {SIDEBAR_AGENTS.map((agentId) => {
                const persona = PERSONAS[agentId];
                const isTyping = typingAgents.has(agentId);
                return (
                  <div key={agentId} className="flex items-center gap-2 px-2 py-1 rounded-md text-sm">
                    <div className="relative flex-shrink-0">
                      <div className={cn("w-2 h-2 rounded-full", isTyping ? "bg-green-500" : "bg-muted-foreground/40")}>
                        {isTyping && (
                          <div className="absolute inset-0 rounded-full bg-green-500 animate-ping opacity-75" />
                        )}
                      </div>
                    </div>
                    <span className={cn("text-sm truncate", isTyping ? "text-foreground" : "text-muted-foreground")}>{persona.name}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
        {projectId && !streaming && (
          <div className="px-4 py-3 border-t border-border">
            <Link href={`/projects/${projectId}`} className="text-xs text-primary hover:underline">
              View project →
            </Link>
          </div>
        )}
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <div className="h-12 border-b border-border flex items-center px-4 gap-3 flex-shrink-0">
          <span className="text-muted-foreground">#</span>
          <span className="font-semibold">project</span>
          {streaming && (
            <div className="flex items-center gap-1.5 ml-2">
              <div className="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" />
              <span className="text-xs text-muted-foreground">generating…</span>
            </div>
          )}
        </div>

        <div className="flex-1 overflow-y-auto py-4 space-y-0.5">
          {!hasMessages && (
            <div className="flex items-center justify-center h-full">
              <div className="text-center space-y-2 max-w-sm px-6">
                <p className="text-2xl font-bold tracking-tight">Ellory</p>
                <p className="text-muted-foreground text-sm">Describe what you want to build and your AI engineering team will build it.</p>
              </div>
            </div>
          )}
          {messages.map((msg, idx) => {
            const prev = messages[idx - 1];
            const showAvatar = !prev || prev.agentId !== msg.agentId || msg.ts - prev.ts > 5 * 60 * 1000;
            return (
              <MessageBubble
                key={msg.id}
                message={msg}
                showAvatar={showAvatar}
                onBuild={(name, desc) => handleCheckpoint(name, desc)}
                onStop={() => handleCheckpoint(null)}
              />
            );
          })}
          {error && (
            <div className="mx-4 my-2 p-3 border border-destructive/50 rounded-md bg-destructive/10 text-sm text-destructive">
              {error}
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        <div className="border-t border-border px-4 py-3 flex-shrink-0">
          {!hasMessages ? (
            <div className="space-y-2">
              <Textarea
                value={idea}
                onChange={(e) => setIdea(e.target.value)}
                placeholder="Describe what you want to build…"
                rows={3}
                className="resize-none"
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                    e.preventDefault();
                    void handleSubmit();
                  }
                }}
              />
              <div className="flex justify-end">
                <Button onClick={() => void handleSubmit()} disabled={!idea.trim() || streaming} size="sm">
                  Build it →
                </Button>
              </div>
            </div>
          ) : streaming ? (
            <div className="flex items-center justify-between">
              <span className="text-sm text-muted-foreground">Your team is working on it…</span>
              <Button variant="outline" size="sm" onClick={handleCancel}>Cancel</Button>
            </div>
          ) : !checkpoint ? (
            <div className="flex justify-end">
              <Button variant="ghost" size="sm" onClick={handleReset}>Start new project</Button>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
