import { LoadPanel } from "./LoadPanel";
import { OptimizePanel } from "./OptimizePanel";
import { ResultPanel } from "./ResultPanel";
import { BuildingsPanel } from "./BuildingsPanel";
import { EditsPanel } from "./EditsPanel";

export function Sidebar() {
  return (
    <aside className="sidebar">
      <LoadPanel />
      <EditsPanel />
      <OptimizePanel />
      <ResultPanel />
      <BuildingsPanel />
    </aside>
  );
}
