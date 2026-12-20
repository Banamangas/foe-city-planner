import { useSettingsStore } from "../stores/settingsStore";

/** The version next to the app's title: "v1.0.4", or "dev" for a build not made from a release. */
export function AppVersion() {
  const version = useSettingsStore((s) => s.version);
  if (!version) return null;
  return <span className="app-version" data-testid="app-version">{/^\d/.test(version) ? `v${version}` : version}</span>;
}
