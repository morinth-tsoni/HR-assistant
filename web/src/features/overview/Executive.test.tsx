import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import "../../app/i18n";
import Executive from "./Executive";

vi.mock("../../app/session", () => ({
  useSession: () => ({ auth: { csrf_token: "csrf" } }),
  useWorkspaceQuery: () => ({
    data: {
      active: 2,
      months: ["2026-10", "2026-11"],
      company: [{ score: 70 }, { score: 60, rate: 80 }],
      departments: [
        { department: "HR", points: [{ hidden: true }, { hidden: true }] },
        {
          department: "Продажи",
          points: [{ score: 70 }, { score: 60, rate: 80 }],
          risk: "yellow",
          reasons: ["score"],
        },
      ],
    },
  }),
}));
afterEach(cleanup);
it("скрывает малый отдел и оставляет разрыв в месячной динамике", () => {
  render(
    <MemoryRouter>
      <Executive />
    </MemoryRouter>,
  );
  expect(
    screen.getByText("Недостаточно ответов для анонимности (< 5)"),
  ).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Отдел"), { target: { value: "HR" } });
  expect(screen.getByRole("img").querySelectorAll("circle")).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("Отдел"), {
    target: { value: "Продажи" },
  });
  expect(screen.getByRole("img").querySelectorAll("circle")).toHaveLength(2);
  expect(screen.getByText("Продажи · Жёлтый")).toBeTruthy();
});
