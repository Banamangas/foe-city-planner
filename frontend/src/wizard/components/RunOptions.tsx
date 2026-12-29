import { useId, useState, type ReactNode } from "react";
import { PACK_MAX_S, PACK_MIN_S, PACK_PRESETS_S } from "../run";
import { useT } from "../wizardStore";

/** A run option as a card: name, what it does, a switch, and its settings while it is on. */
export function RunOption({ title, hint, checked, onChange, children }: {
  title: string; hint: string; checked: boolean; onChange: (on: boolean) => void; children?: ReactNode;
}) {
  const id = useId();
  return (
    <div className={`run-option${checked ? " on" : ""}`}>
      <label className="run-option-head">
        <span className="run-option-title" id={`${id}-title`}>{title}</span>
        <input
          type="checkbox"
          role="switch"
          className="toggle"
          checked={checked}
          aria-labelledby={`${id}-title`}
          aria-describedby={`${id}-hint`}
          onChange={(e) => onChange(e.target.checked)}
        />
        <span className="run-option-hint" id={`${id}-hint`}>{hint}</span>
      </label>
      {checked && children}
    </div>
  );
}

/** How long to pack: the presets, or the player's own number of seconds. `extra`: time on top of a run. */
export function PackTime({ seconds, onChange, label: name, extra = true, disabled = false }: {
  seconds: number; onChange: (s: number) => void; label?: string; extra?: boolean; disabled?: boolean;
}) {
  const t = useT();
  const [custom, setCustom] = useState(!PACK_PRESETS_S.includes(seconds));
  // The raw text, so a number can be typed digit by digit; only valid ones are passed on.
  const [text, setText] = useState(String(seconds));
  const type = (raw: string) => {
    setText(raw);
    const n = Math.round(Number(raw));
    if (raw.trim() && Number.isFinite(n) && n >= PACK_MIN_S && n <= PACK_MAX_S) onChange(n);
  };
  const label = (s: number) => (s < 60 ? t("run.seconds", { n: s }) : t("run.minutes", { n: s / 60 }));
  return (
    <div className="segments" role="group" aria-label={name ?? t("run.packTime")}>
      {PACK_PRESETS_S.map((s) => (
        <button
          key={s}
          type="button"
          disabled={disabled}
          className={!custom && seconds === s ? "on" : undefined}
          aria-pressed={!custom && seconds === s}
          onClick={() => { setCustom(false); onChange(s); }}
        >
          {extra && "+"}{label(s)}
        </button>
      ))}
      <button
        type="button"
        disabled={disabled}
        className={custom ? "on" : undefined}
        aria-pressed={custom}
        onClick={() => { setCustom(true); setText(String(seconds)); }}
      >
        {t("run.custom")}
      </button>
      {custom && (
        <label className="run-custom">
          <input
            type="number"
            disabled={disabled}
            min={PACK_MIN_S}
            max={PACK_MAX_S}
            value={text}
            onChange={(e) => type(e.target.value)}
            onBlur={() => setText(String(seconds))}
          />
          {t("run.customSeconds")}
        </label>
      )}
    </div>
  );
}
