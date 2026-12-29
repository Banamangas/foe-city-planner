// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { useCityStore } from "../stores/cityStore";
import { useWizardStore } from "../wizard/wizardStore";
import type { EditReport, LoadResponse } from "../types";
import { PreviewStatus, useEditPreview } from "./EditPreview";

const store = useCityStore.getState;
const city = { city_id: "a", buildings: [], edits: { remove: [1], add: [] } } as unknown as LoadResponse;
const ok = { report: {
  preview_id: "current", space: { fits_without_roads: true }, not_composable: [],
} as unknown as EditReport };
function Editor({ advanced }: { advanced: boolean }) {
  const ready = useEditPreview(advanced);
  return <><PreviewStatus /><button disabled={!ready}>Run</button></>;
}
const blocked = () => (screen.getByText("Run") as HTMLButtonElement).disabled;
const tick = () => act(async () => { await vi.advanceTimersByTimeAsync(450); });

beforeEach(() => {
  vi.useFakeTimers();
  useWizardStore.getState().setLang("en");
  store().setCity(city);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); store().reset(); });

it.each([false, true])("ignores delayed edits, reimports and undo (advanced=%s)", async advanced => {
  const pending: ((r: typeof ok) => void)[] = [];
  const preview = vi.spyOn(api, "apiPreviewEdits").mockImplementation(() => new Promise(resolve => pending.push(resolve)));
  const save = vi.spyOn(api, "apiSaveEdits").mockResolvedValue(undefined);
  render(<Editor advanced={advanced} />);
  expect(blocked()).toBe(true);
  await tick();
  act(() => store().setEdits({ ...store().edits, relink: { 1: 2 } }));
  await tick();
  expect(preview.mock.calls[1][1].relink).toEqual({ 1: 2 });
  await act(async () => pending[0](ok));
  expect(blocked()).toBe(true);
  act(() => store().setCity({ ...city }));
  await tick();
  await act(async () => pending[1](ok));
  expect(blocked()).toBe(true);
  await act(async () => pending[2](ok));
  expect(blocked()).toBe(false);
  act(() => store().setEdits({ ...store().edits, remove: [2] }));
  expect(store().editReport).toBeNull();
  await tick();
  fireEvent.click(screen.getByText("Undo all changes"));
  await act(async () => pending[3](ok));
  await tick();
  expect(store().editReport).toBeNull();
  expect(blocked()).toBe(false);
  expect(preview).toHaveBeenCalledTimes(4);
  expect(save).toHaveBeenCalledTimes(advanced ? 1 : 0);
});

it.each([
  [{ protected_id: 1 }, /Great Buildings cannot be stored/],
  [{ max_count: 50 }, /at most 50 copies/], [{ space: { overflow: 12 } }, /12 squares too many/], [{}, /can't be used: unknown building/],
])("explains a refusal and offers no pointless retry", async (body, text) => {
  vi.spyOn(api, "apiPreviewEdits").mockRejectedValue(new api.RefusedError("unknown building", body));
  render(<Editor advanced={false} />);
  await tick();
  screen.getByText(text);
  expect(screen.queryByText("Retry")).toBeNull();
  expect(blocked()).toBe(true);
  screen.getByText("Undo all changes");
});

it("saves a plan that does not fit yet, and still blocks the run", async () => {
  vi.spyOn(api, "apiPreviewEdits").mockResolvedValue({ report: {
    ...ok.report, space: { ...ok.report.space, fits_without_roads: false } } });
  const save = vi.spyOn(api, "apiSaveEdits").mockResolvedValue(undefined);
  render(<Editor advanced />);
  act(() => store().setEdits({ remove: [], add: [{ width: 20, length: 20, count: 9 }] }));
  await tick();
  expect(save).toHaveBeenCalledTimes(1);
  expect(blocked()).toBe(true);
});

it("blocks after failure, malformed preview, overflow and impossible chain until a valid retry", async () => {
  vi.spyOn(api, "apiPreviewEdits").mockRejectedValueOnce(Error("offline"))
    .mockResolvedValueOnce({ report: {} as EditReport })
    .mockResolvedValueOnce({ report: { ...ok.report, space: { ...ok.report.space, fits_without_roads: false } } })
    .mockResolvedValueOnce({ report: { ...ok.report, not_composable: [{ names: [], members: [] }] } })
    .mockResolvedValue(ok);
  render(<Editor advanced={false} />);
  for (let i = 0; i < 4; i++) {
    await tick();
    expect(blocked()).toBe(true);
    if (i < 2) fireEvent.click(screen.getByText("Retry"));
    else act(() => store().setEdits({ remove: [i], add: [] }));
  }
  await tick();
  expect(blocked()).toBe(false);
});

it.each([true, false])("blocks a deficit after restore and accepts correction to zero (advanced=%s)", async advanced => {
  const withFree = (free: number) => ({ report: { ...ok.report, population: {
    after: { free }, shortfall: Math.max(0, -free),
  } } as EditReport });
  vi.spyOn(api, "apiPreviewEdits").mockResolvedValueOnce(withFree(-10)).mockResolvedValueOnce(withFree(0));
  vi.spyOn(api, "apiSaveEdits").mockResolvedValue(undefined);
  render(<Editor advanced={advanced} />);
  await tick();
  expect(blocked()).toBe(true);
  act(() => store().setEdits({ remove: [1, 2], add: [] }));
  await tick();
  expect(blocked()).toBe(false);
});

it("does not let an unverified addition hide a known shortage", async () => {
  const report = { ...ok.report, population: { shortfall: null, needs_proof: true } } as EditReport;
  vi.spyOn(api, "apiPreviewEdits").mockResolvedValue({ report });
  render(<Editor advanced={false} />);
  await tick();
  expect(blocked()).toBe(true);
});
