import type { BundleData, ProjectAnalysisBundle } from "./types";

/**
 * Only explicit `NEXT_PUBLIC_DEMO_MODE=true` enables the fixture. The fixture
 * JSON is loaded lazily so default API mode never reads it.
 */
export const DEMO_PROJECT_ID = "proj_demo_001";

export function isDemoMode(): boolean {
  return process.env.NEXT_PUBLIC_DEMO_MODE === "true";
}

export function bundleFromAnalysis(bundle: ProjectAnalysisBundle): BundleData {
  return {
    project: bundle.project,
    documents: bundle.documents,
    analysis_job: bundle.analysis_job,
    requirements: bundle.requirements,
    matches: bundle.matches,
    risks: bundle.risks,
    tasks: bundle.tasks,
    provider_runs: bundle.provider_runs ?? [],
    parsed_documents: bundle.parsed_documents ?? [],
  };
}

export async function loadDemoAnalysisBundle(): Promise<ProjectAnalysisBundle> {
  const module = await import("@/fixtures/complete_analysis.json");
  return module.default as unknown as ProjectAnalysisBundle;
}

export async function loadDemoBundle(): Promise<BundleData> {
  return bundleFromAnalysis(await loadDemoAnalysisBundle());
}
