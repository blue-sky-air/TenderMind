import type { DemoData } from "./types";
import rawData from "../../fixtures/demo-data.json";

export const demoData = rawData as DemoData;

export function getDocumentMap(data: DemoData = demoData) {
  return new Map(data.documents.map((document) => [document.id, document]));
}

export function getTaskForRequirement(requirementId: string, data: DemoData = demoData) {
  return data.tasks.find((task) => task.requirement_id === requirementId);
}
