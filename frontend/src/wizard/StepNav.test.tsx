// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StepPage } from "./StepNav";
import { useWizardStore } from "./wizardStore";

beforeEach(() => {
  useWizardStore.getState().setLang("en");
  vi.stubGlobal("innerHeight", 900);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
    () => new DOMRect(0, -window.scrollY, 1000, 900),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("repeats the footer only when it falls below the fold, regardless of scroll position", () => {
  render(<StepPage title="City" canBack canNext onBack={vi.fn()} onNext={vi.fn()}>Summary</StepPage>);
  expect(screen.getAllByText("Next")).toHaveLength(1);
  vi.stubGlobal("innerHeight", 750);
  fireEvent.resize(window);
  expect(screen.getAllByText("Next")).toHaveLength(2);
  vi.stubGlobal("scrollY", 150);
  fireEvent.resize(window);
  expect(screen.getAllByText("Next")).toHaveLength(2);
  vi.stubGlobal("innerHeight", 950);
  fireEvent.resize(window);
  expect(screen.getAllByText("Next")).toHaveLength(1);
});

it("responds to content growth and keeps both pairs in sync with navigation guards", () => {
  let resize: () => void;
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { resize = callback; }
    observe() {}
    disconnect = disconnect;
  });
  const onBack = vi.fn();
  const onNext = vi.fn();
  const page = (enabled: boolean) => (
    <StepPage title="Optimize" canBack={enabled} canNext={enabled} onBack={onBack} onNext={onNext}>
      Progress
    </StepPage>
  );
  const view = render(page(false));
  vi.mocked(HTMLElement.prototype.getBoundingClientRect).mockReturnValue(new DOMRect(0, 0, 1000, 1200));
  act(() => resize());
  const buttons = screen.getAllByRole("button") as HTMLButtonElement[];
  expect(buttons.map(b => b.textContent)).toEqual(["Back", "Next", "Back", "Next"]);
  expect(buttons.every(b => b.disabled)).toBe(true);
  view.rerender(page(true));
  expect(buttons.every(b => !b.disabled)).toBe(true);
  fireEvent.click(buttons[0]);
  fireEvent.click(buttons[1]);
  expect(onBack).toHaveBeenCalledTimes(1);
  expect(onNext).toHaveBeenCalledTimes(1);
  view.unmount();
  expect(disconnect).toHaveBeenCalledOnce();
});
