import { ProjectReport } from "@/components/ProjectReport";

export default async function ProjectReportPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return <ProjectReport projectId={projectId} />;
}
