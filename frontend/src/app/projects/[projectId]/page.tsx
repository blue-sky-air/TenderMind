import { ProjectWorkbench } from "@/components/ProjectWorkbench";

export default async function ProjectPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return <ProjectWorkbench projectId={projectId} />;
}
