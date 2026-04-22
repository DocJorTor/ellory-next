export type RefinedIdea = {
  title: string;
  target_audience: string;
  core_problem: string;
  key_risks: string[];
  improvements: string[];
  scope: string;
};

export type Decision = {
  question: string;
  options_considered: string[];
  chosen: string;
  rationale: string;
  tradeoffs: string[];
};

export type ComponentSpec = {
  name: string;
  responsibility: string;
  stack: string;
  interactions: string[];
};

export type DataEntity = {
  name: string;
  key_fields: string[];
  relationships: string[];
};

export type ArchitectureProposal = {
  summary: string;
  components: ComponentSpec[];
  data_model: DataEntity[];
  routing_strategy: string;
  integration_points: string[];
  open_questions: string[];
  revision_notes: string;
};

export type CriticReview = {
  score: number;
  approved: boolean;
  strengths: string[];
  weaknesses: string[];
  decision_conflicts: string[];
  missing_decisions: string[];
  required_revisions: string[];
};

export type ResearchNote = {
  library: string;
  library_id: string;
  query: string;
  docs: string;
};

export type PlannedFile = {
  path: string;
  purpose: string;
  key_contents: string[];
};

export type PlanPhase = {
  name: string;
  goal: string;
  files: PlannedFile[];
  dependencies: string[];
  verification: string[];
};

export type ImplementationPlan = {
  phases: PlanPhase[];
  notes: string;
};

export type BootstrapStep = {
  step: string;
  cmd: string[];
  exit_code: number;
  stdout: string;
  stderr: string;
};

export type BuildPhase = {
  phase: string;
  status: "completed" | "error";
  duration_s: number;
  message_count: number;
  tool_counts: Record<string, number>;
  files_written: string[];
  files_deleted: string[];
  shell_runs: Array<{
    cmd: string[] | null;
    exit_code: number | null;
    stdout_preview: string;
    stderr_preview: string;
  }>;
  final_summary: string;
  error?: string;
};

export type CodeReviewEntry = {
  score: number;
  approved: boolean;
  summary: string;
  security_concerns: string[];
  startup_blockers: string[];
  antipatterns: string[];
  best_practice_violations: string[];
  required_fixes: string[];
};

export type FixerPass = {
  pass: number;
  status: "clean" | "fixed" | "remaining" | "diagnose_error" | "agent_error";
  duration_s: number;
  typecheck_passing: boolean;
  lint_passing: boolean;
  typecheck_exit: number;
  lint_exit: number;
  message_count: number;
  tool_counts: Record<string, number>;
  files_written: string[];
  shell_runs: Array<{
    cmd: string[] | null;
    exit_code: number | null;
    stdout_preview: string;
    stderr_preview: string;
  }>;
  final_summary: string;
  error?: string;
};

export type GenerateResponse = {
  project_id: string;
  thread_id: string;
  refined_idea: RefinedIdea;
  decisions: Decision[];
  architecture_proposals: ArchitectureProposal[];
  critic_reviews: CriticReview[];
  research_notes: ResearchNote[];
  implementation_plan: ImplementationPlan | null;
  design_brief: DesignBrief | null;
  bootstrap_log: BootstrapStep[];
  build_log: BuildPhase[];
  fixer_passes: FixerPass[];
  code_reviews: CodeReviewEntry[];
};

const API_BASE =
  process.env.NEXT_PUBLIC_ELLORY_API ?? "http://127.0.0.1:8000";

export async function generate(idea: string): Promise<GenerateResponse> {
  const res = await fetch(`${API_BASE}/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ idea }),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`generate failed: ${res.status} ${text}`);
  }
  return (await res.json()) as GenerateResponse;
}
