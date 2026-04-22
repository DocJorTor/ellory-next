export type RefinedIdea = {
  title: string;
  target_audience: string;
  core_problem: string;
  key_risks: string[];
  improvements: string[];
  scope: string;
};

export type GenerateResponse = {
  project_id: string;
  thread_id: string;
  refined_idea: RefinedIdea;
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
