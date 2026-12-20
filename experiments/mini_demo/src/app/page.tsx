import { Workbench } from "@/components/Workbench";
import { demoData } from "@/lib/data";

export default function HomePage() {
  return <Workbench data={demoData} />;
}
