import { useEffect, useRef, useState } from "react";
import { useSettingsStore } from "../stores/settingsStore";
import { type About, copyText, formatReport, pageInfo } from "./bugReport";
import { useT, useWizardStore } from "./wizardStore";

function BugReportInfo() {
  const t = useT();
  const lang = useWizardStore((s) => s.lang);
  const pictures = useSettingsStore((s) => s.pictures);
  const [about, setAbout] = useState<About | null>(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    let live = true;
    fetch("/api/about")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: About) => { if (live) setAbout(d); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [pictures]);   // the text lists the settings: refresh it when one changes
  const text = about ? formatReport(about, pageInfo(lang)) : "";
  const copy = async () => setCopied((await copyText(text, area.current)) ? "copied" : "failed");
  return (
    <section className="bug-report" aria-label={t("settings.bugReport")}>
      <h4>{t("settings.bugReport")}</h4>
      <p className="private-note">{t("settings.bugReportHelp")}</p>
      {failed && <p className="private-note">{t("settings.bugReportUnavailable")}</p>}
      {about && (
        <>
          <textarea ref={area} className="bug-report-text" readOnly value={text} rows={8}
                    spellCheck={false} aria-label={t("settings.bugReport")} data-testid="bug-report-text"
                    onFocus={(e) => e.currentTarget.select()} />
          <div className="bug-report-actions">
            <button type="button" className="btn" onClick={() => void copy()}>{t("settings.bugReportCopy")}</button>
            <span className="private-note" role="status">
              {copied === "copied" ? t("settings.bugReportCopied") : copied === "failed" ? t("settings.bugReportCopyFailed") : ""}
            </span>
          </div>
        </>
      )}
    </section>
  );
}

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
        <BugReportInfo />
        <div className="settings-close">
          <button type="button" className="btn primary" onClick={onClose}>{t("guide.close")}</button>
        </div>
      </div>
    </div>
  );
}
