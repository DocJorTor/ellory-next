from pydantic import BaseModel, Field


class RefinedIdea(BaseModel):
    title: str = Field(description="A concise product name or working title.")
    target_audience: str = Field(
        description="The primary audience for this product. Who feels the pain, who pays, who benefits."
    )
    core_problem: str = Field(
        description="The single most important problem this product solves, stated in one or two sentences."
    )
    key_risks: list[str] = Field(
        description="Top 3-5 risks to the product succeeding (market, technical, behavioral, or regulatory).",
        min_length=1,
    )
    improvements: list[str] = Field(
        description="Specific ways the raw idea can be sharpened or improved to increase success odds.",
        min_length=1,
    )
    scope: str = Field(
        description="A crisp scope statement for the MVP: what's in, what's explicitly out."
    )
    explicit_user_constraints: list[str] = Field(
        default_factory=list,
        description=(
            "Any preferences or requirements the user explicitly stated in their raw idea — "
            "tech choices, style direction, coding conventions, or anything else. "
            "Extract verbatim or near-verbatim. Examples: "
            "'use Clerk for authentication', "
            "'use local Postgres (not a managed service)', "
            "'use Stripe for payments', "
            "'minimal dark UI with a terminal aesthetic', "
            "'no external UI libraries — plain Tailwind only', "
            "'follow the feature-folder structure'. "
            "Leave empty if the user expressed no specific preferences. "
            "Do NOT infer or recommend — only extract verbatim user intent. "
            "These are BINDING — downstream nodes must not override them."
        ),
    )


class Decision(BaseModel):
    question: str = Field(
        description="The single architectural or strategic decision being made, phrased as a question."
    )
    options_considered: list[str] = Field(
        description="2-4 realistic alternatives considered before picking.", min_length=2
    )
    chosen: str = Field(
        description="The specific chosen option. Be concrete — name libraries, services, or patterns, not abstractions."
    )
    rationale: str = Field(
        description="Why this option was picked over the alternatives, in one or two sentences."
    )
    tradeoffs: list[str] = Field(
        description="What is given up by choosing this option — be honest.",
        min_length=1,
    )


class ComponentSpec(BaseModel):
    name: str = Field(description="Component name (e.g. 'AuthService', 'BillSplitter', 'PaymentWebhookHandler').")
    responsibility: str = Field(description="What this component is responsible for, one or two sentences.")
    stack: str = Field(description="Concrete libraries/services used (e.g. 'Next.js Route Handler + Auth.js').")
    interactions: list[str] = Field(
        description="Other components or external services this interacts with.",
        default_factory=list,
    )


class DataEntity(BaseModel):
    name: str = Field(description="Entity name (e.g. 'User', 'Bill', 'Settlement').")
    key_fields: list[str] = Field(description="The 3-8 most important fields, with their rough types.", min_length=1)
    relationships: list[str] = Field(
        description="How this entity relates to others (e.g. 'belongs to User', 'has many LineItems').",
        default_factory=list,
    )


class ArchitectureProposal(BaseModel):
    summary: str = Field(description="One-paragraph overall architecture summary.")
    components: list[ComponentSpec] = Field(
        description="The main components of the system. Prefer fewer, clearer components over many tiny ones.",
        min_length=2,
    )
    data_model: list[DataEntity] = Field(
        description="Core data entities and their relationships.", min_length=1
    )
    routing_strategy: str = Field(
        description="How pages/routes are organized. Use concrete paths where possible."
    )
    integration_points: list[str] = Field(
        description="External services, APIs, or third-party dependencies the system relies on.",
        default_factory=list,
    )
    open_questions: list[str] = Field(
        description="Things the architect is unsure about and wants the critic to weigh in on.",
        default_factory=list,
    )
    revision_notes: str = Field(
        default="",
        description="What changed since the previous revision — empty on the first pass.",
    )


class CriticReview(BaseModel):
    score: int = Field(
        ge=1, le=10, description="Overall quality score for this architecture proposal, 1-10."
    )
    approved: bool = Field(
        description="True iff score >= 9 AND all known issues are addressed. Be strict."
    )
    strengths: list[str] = Field(
        description="Specific things the architecture does well.",
        default_factory=list,
    )
    weaknesses: list[str] = Field(
        description="Specific, concrete weaknesses in the architecture.",
        default_factory=list,
    )
    decision_conflicts: list[str] = Field(
        description=(
            "Prior decisions (made by the Decision Engine) that conflict with this architecture "
            "OR that are stale/suboptimal given current (late 2025 / 2026) ecosystem best practices. "
            "Be specific: name the decision and what to reconsider."
        ),
        default_factory=list,
    )
    missing_decisions: list[str] = Field(
        description=(
            "Decisions this architecture depends on but that haven't been explicitly made yet — "
            "e.g. state management, caching strategy, deployment region. Name them concretely."
        ),
        default_factory=list,
    )
    required_revisions: list[str] = Field(
        description=(
            "Specific, actionable changes the Architect must make in the next revision to reach "
            "an approved score. Leave empty if approved."
        ),
        default_factory=list,
    )


class PlannedFile(BaseModel):
    path: str = Field(
        description="Workspace-relative file path to create (e.g. 'app/lib/auth.ts', 'db/schema.sql')."
    )
    purpose: str = Field(description="One-line description of what this file is for.")
    key_contents: list[str] = Field(
        description="The main exports, functions, classes, or sections this file should contain.",
        default_factory=list,
    )


class PlanPhase(BaseModel):
    name: str = Field(
        description=(
            "Phase name. Prefer the standard ordering: 'Dependency Manifest', 'Data Models', "
            "'Core Services', 'UI', 'Integration'. Deviate only if the project genuinely requires it."
        )
    )
    goal: str = Field(description="What this phase accomplishes, one or two sentences.")
    files: list[PlannedFile] = Field(
        description="Files to create or modify in this phase.", default_factory=list
    )
    dependencies: list[str] = Field(
        description="Names of prior phases this depends on.",
        default_factory=list,
    )
    verification: list[str] = Field(
        description="How to verify this phase is complete (commands to run, things to inspect).",
        default_factory=list,
    )


class ResearchQuery(BaseModel):
    library: str = Field(
        description="Human-readable library name, e.g. 'Next.js', 'Drizzle', 'Clerk'."
    )
    query: str = Field(
        description=(
            "Specific, focused question about this library (what to fetch from the docs). "
            "Examples: 'App Router server actions and middleware patterns', "
            "'Drizzle schema definition and type inference', 'Clerk organizations and RBAC'."
        )
    )


class ResearchQueryPlan(BaseModel):
    """LLM picks 3-8 library-specific questions to research before architecture design."""

    queries: list[ResearchQuery] = Field(min_length=3, max_length=10)


class UpgradeFeature(BaseModel):
    feature_name: str = Field(
        description="Short name for this feature, e.g. 'User Authentication', 'Database Persistence', 'Email Notifications'."
    )
    description: str = Field(
        description="What gets added or changed in this upgrade, in 1-2 sentences."
    )
    rationale: str = Field(
        description="Why this is the logical next step after the MVP, in 1-2 sentences."
    )
    affected_files: list[str] = Field(
        default_factory=list,
        description="Estimated workspace-relative file paths that will be created or significantly modified.",
    )
    complexity: str = Field(
        description="Implementation complexity: 'low' (< 1 hour), 'medium' (1-3 hours), or 'high' (3+ hours)."
    )
    requires: list[str] = Field(
        default_factory=list,
        description=(
            "feature_name values of other upgrade features that must be completed before this one. "
            "Example: 'Database Persistence' must precede 'User Authentication' if auth uses the DB."
        ),
    )


class ImplementationPlan(BaseModel):
    phases: list[PlanPhase] = Field(
        description="Ordered MVP phases. Order matters — later phases depend on earlier ones.",
        min_length=2,
    )
    upgrade_roadmap: list[UpgradeFeature] = Field(
        default_factory=list,
        description=(
            "Ordered list of production feature upgrades to apply after the MVP is approved by the user. "
            "Start with foundational upgrades (database, auth) before dependent ones (payments, email, etc.). "
            "Each upgrade is applied one at a time, with user approval before each step. "
            "Leave empty if the MVP is already a complete production app."
        ),
    )
    notes: str = Field(
        default="",
        description=(
            "Overall implementation notes, caveats, or cross-cutting concerns. "
            "If the architecture wasn't fully approved, acknowledge unresolved weaknesses here."
        ),
    )


class ColorToken(BaseModel):
    name: str = Field(
        description=(
            "Token name matching shadcn/Tailwind 4 convention. Pick from: "
            "`background`, `foreground`, `card`, `card-foreground`, `popover`, `popover-foreground`, "
            "`primary`, `primary-foreground`, `secondary`, `secondary-foreground`, "
            "`muted`, `muted-foreground`, `accent`, `accent-foreground`, "
            "`destructive`, `destructive-foreground`, `border`, `input`, `ring`."
        )
    )
    light: str = Field(
        description="OKLCH value for light mode, e.g. `oklch(0.985 0 0)`."
    )
    dark: str = Field(
        description="OKLCH value for dark mode, e.g. `oklch(0.145 0 0)`."
    )


class TypographyRule(BaseModel):
    element: str = Field(
        description="What it targets: `display`, `h1`, `h2`, `h3`, `body`, `muted`, `mono`, `code`."
    )
    classes: str = Field(
        description=(
            "Concrete Tailwind classes. Use the type scale, never one-off sizes. "
            "Reject `text-7xl+` hero numbers, gradient-clip-text, and `font-black` except "
            "for a single controlled display element. Prefer `font-semibold` + restrained sizing."
        )
    )


class DesignBrief(BaseModel):
    """Opinionated visual + component direction that the Builder must follow.

    Produced after the plan, before bootstrap. Makes design a first-class
    artifact instead of letting the Builder improvise visuals per-phase.
    """

    direction_summary: str = Field(
        description=(
            "One or two sentences naming the aesthetic direction — e.g. "
            "'Linear-inspired minimal dashboard with dense information hierarchy', "
            "'Vercel product marketing: generous whitespace, mono-accent, no ornamentation', "
            "'Notion-style document editor with muted surfaces and structured grids'. "
            "Commit to ONE direction. Never 'modern and clean' (meaningless)."
        )
    )

    palette: list[ColorToken] = Field(
        description=(
            "OKLCH color tokens. Must use the shadcn token names listed above — "
            "NEVER invent custom color names like `water-500` or `brand-primary`. "
            "Include at minimum: background, foreground, primary, primary-foreground, "
            "muted, muted-foreground, border. A restrained palette (2-3 accent colors max) "
            "beats a rainbow."
        ),
        min_length=5,
    )

    typography: list[TypographyRule] = Field(
        description=(
            "Concrete type scale. No gradient-clip-text. No `text-7xl+` display numbers "
            "unless the entire product is a number (e.g. a counter app). Prefer "
            "`font-semibold tracking-tight` for headings, `font-medium` for body bold."
        ),
        min_length=3,
    )

    required_shadcn_components: list[str] = Field(
        description=(
            "shadcn component slugs to install with `pnpm dlx shadcn@latest add ...` "
            "before the Builder starts. Default baseline for any app: "
            "`button`, `card`, `input`, `label`, `separator`, `badge`, `skeleton`, `sonner`. "
            "Add per-product: `dialog`, `dropdown-menu`, `select`, `tabs`, `table`, "
            "`avatar`, `sheet`, `tooltip`, `popover`, `command` as appropriate. "
            "Use the exact shadcn CLI slug (lowercase, hyphens)."
        ),
        min_length=6,
    )

    layout_patterns: list[str] = Field(
        description=(
            "Concrete layout rules the Builder must follow. Examples: "
            "'Use a 12-column grid with max-w-6xl centered container'; "
            "'Wrap every primary content block in a <Card> with <CardHeader>/<CardContent>'; "
            "'Sidebar + main split at lg: breakpoint'; "
            "'Stacked full-width sections with py-24 spacing between'. "
            "Forbid ad-hoc centered-everything stacks."
        ),
        min_length=2,
    )

    anti_patterns: list[str] = Field(
        description=(
            "Explicit don't-list for the Builder. Include at minimum: "
            "'No gradient-clip-text headlines (`bg-gradient-to-r ... bg-clip-text text-transparent`)'; "
            "'No hero display numbers > text-6xl unless the number IS the product'; "
            "'No `hover:scale-*` or `active:scale-*` transitions'; "
            "'No emoji in UI chrome — use lucide-react icons'; "
            "'Never override shadcn components with classNames that replace their variant/size styles'; "
            "'Never invent color names — use theme tokens only (bg-primary, bg-card, bg-muted, etc.)'; "
            "'No `shadow-2xl` on buttons'; "
            "'No `font-black` everywhere — reserve for a single display element per page'."
        ),
        min_length=4,
    )


class CodeReview(BaseModel):
    """Final quality gate on the generated workspace."""

    score: int = Field(
        ge=1,
        le=10,
        description=(
            "1-10. 9-10 = ships. 8 = approvable with minor required_fixes. "
            "5-7 = needs revisions. 1-4 = fundamentally broken."
        ),
    )
    approved: bool = Field(
        description="True iff score >= 8 AND required_fixes is empty. Be strict."
    )
    summary: str = Field(
        description="One paragraph overall assessment of the generated project."
    )
    security_concerns: list[str] = Field(
        default_factory=list,
        description=(
            "Specific security issues: hardcoded secrets, unsafe deserialization, "
            "missing auth checks on server actions, client-side exposure of server keys, etc."
        ),
    )
    startup_blockers: list[str] = Field(
        default_factory=list,
        description=(
            "Things that would prevent the app from building or starting: unresolved "
            "imports, missing deps, tsc/build failures, env vars with no loader."
        ),
    )
    antipatterns: list[str] = Field(
        default_factory=list,
        description=(
            "Patterns that are legal but questionable: setState inside useEffect, "
            "missing error boundaries, data fetching in Client Components when a "
            "Server Component would work, over-fetching, etc."
        ),
    )
    best_practice_violations: list[str] = Field(
        default_factory=list,
        description=(
            "Stack-specific best-practice violations — e.g. Tailwind 3 config patterns "
            "in a Tailwind 4 project, React 18 idioms in a React 19 project, Next.js "
            "Pages Router patterns in App Router code."
        ),
    )
    required_fixes: list[str] = Field(
        default_factory=list,
        description=(
            "SPECIFIC, ACTIONABLE fixes a Builder / Fixer could apply to reach approval. "
            "Each item should name the file and the change needed. Empty iff approved."
        ),
    )
