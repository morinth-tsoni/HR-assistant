import type { Scenario } from "../../api";
import type { IconName } from "../../shared/ui/Icon";
export type Direction = { path: string; scenario: Scenario; name: IconName; description: string; color: string };
export const directions: Direction[] = [
  { path: "/adaptation", scenario: "onboarding", name: "adaptation", description: "onboardingCopy", color: "blue" },
  { path: "/team", scenario: "pulse", name: "team", description: "pulseCopy", color: "violet" },
  { path: "/exits", scenario: "exit", name: "exits", description: "exitCopy", color: "sand" },
];
export const surveyListPath = (scenario: Scenario) => directions.find((item) => item.scenario === scenario)?.path + "/surveys";
export const listPath = (scenario: Scenario) => directions.find((item) => item.scenario === scenario) ? surveyListPath(scenario) : "/surveys";
