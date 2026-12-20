import rawFixture from "@/fixtures/complete_analysis.json";
import { bundleFromAnalysis } from "@/lib/demo";
import type { BundleData, ProjectAnalysisBundle } from "@/lib/types";

/** Exact P1-00 contract example used only by Demo Mode and its tests. */
export const contractFixture = rawFixture as unknown as ProjectAnalysisBundle;

export const fixtureBundle: BundleData = bundleFromAnalysis(contractFixture);
