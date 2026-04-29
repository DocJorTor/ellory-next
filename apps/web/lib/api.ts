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
  upgrade_roadmap: UpgradeFeature[];
  notes: string;
};

export type UpgradeFeature = {
  feature_name: string;
  description: string;
  rationale: string;
  affected_files: string[];
  complexity: "low" | "medium" | "high";
  requires: string[];
};

export type UpgradeHistoryEntry = {
  feature_name: string;
  status: "completed" | "skipped" | "error" | "in_progress";
  error?: string;
};

export type CheckpointPayload = {
  eligible_features: UpgradeFeature[];
  completed: UpgradeHistoryEntry[];
  total: number;
};

export type FeaturesResponse = {
  upgrade_roadmap: UpgradeFeature[];
  upgrade_history: UpgradeHistoryEntry[];
  eligible: UpgradeFeature[];
  ineligible: UpgradeFeature[];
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
  status: "clean" | "fixed" | "remaining" | "build_remaining" | "diagnose_error" | "agent_error";
  duration_s: number;
  typecheck_passing: boolean;
  lint_passing: boolean;
  tests_passing: boolean;
  build_passing: boolean;
  typecheck_exit: number;
  lint_exit: number;
  tests_exit: number;
  build_exit: number;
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

export type TestLogEntry = {
  type: "mvp_tests" | "feature_tests";
  status: "completed" | "error";
  duration_s: number;
  files_written: string[];
  final_summary: string;
  feature?: string;
  message_count?: number;
  tool_counts?: Record<string, number>;
};

export type ColorToken = {
  name: string;
  light: string;
  dark: string;
};

export type TypographyRule = {
  element: string;
  classes: string;
};

export type DesignBrief = {
  direction_summary: string;
  palette: ColorToken[];
  typography: TypographyRule[];
  required_shadcn_components: string[];
  layout_patterns: string[];
  anti_patterns: string[];
};

export type SetupDocs = {
  readme: string;
  docker_compose: string | null;
  files_written: string[];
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
  setup_docs: SetupDocs | null;
};

export type ProjectStatus = "created" | "running" | "completed" | "failed";

export type ProjectSummary = {
  id: string;
  title: string;
  raw_idea: string;
  status: ProjectStatus;
  created_at: string;
  updated_at: string;
};

export type ProjectDetail = ProjectSummary & {
  refined_idea: RefinedIdea | null;
  decisions: Decision[];
  architecture_proposals: ArchitectureProposal[];
  critic_reviews: CriticReview[];
  implementation_plan: ImplementationPlan | null;
  code_reviews: CodeReviewEntry[];
  last_run_error: string | null;
  last_run_started_at: string | null;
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

export async function listProjects(): Promise<ProjectSummary[]> {
  const res = await fetch(`${API_BASE}/projects`);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`listProjects failed: ${res.status} ${text}`);
  }
  return (await res.json()) as ProjectSummary[];
}

export async function getProject(id: string): Promise<ProjectDetail> {
  const res = await fetch(`${API_BASE}/projects/${id}`);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`getProject failed: ${res.status} ${text}`);
  }
  return (await res.json()) as ProjectDetail;
}

export async function getFeatures(projectId: string): Promise<FeaturesResponse> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/features`);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`getFeatures failed: ${res.status} ${text}`);
  }
  return (await res.json()) as FeaturesResponse;
}
