import { useEffect } from "react";
import { useSettingsStore } from "../stores/settingsStore";
import { useT, useWizardStore } from "./wizardStore";

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const { pictures, usage, load, setPictures, clearPictures } = useSettingsStore();
  useEffect(() => { void load(); }, [load]);
  const mb = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 }).format((usage?.bytes ?? 0) / 1e6);
  return (
    <div className="guide-backdrop" role="dialog" aria-modal="true" aria-label={t("settings.title")}>
      <div className="guide-modal settings-dialog">
        <h3>{t("settings.title")}</h3>
        <label className="settings-row">
          <input type="checkbox" checked={pictures} onChange={(e) => void setPictures(e.target.checked)} />
          {" "}{t("settings.pictures")}
        </label>
        <p className="private-note">{t("settings.picturesPrivacy")}</p>
        <p className="private-note" data-testid="pictures-usage">
          {t("settings.picturesCached", { n: usage?.count ?? 0, mb })}
        </p>
        <button type="button" className="btn" disabled={!usage?.count} onClick={() => void clearPictures()}>
          {t("settings.picturesClear")}
        </button>
        <div className="settings-close">
          <button type="button" className="btn primary" onClick={onClose}>{t("guide.close")}</button>
        </div>
      </div>
    </div>
  );
}
