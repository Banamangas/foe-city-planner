import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useT } from "./wizardStore";

type Props = {
  canBack: boolean;
  canNext: boolean;
  onBack: () => void;
  onNext: () => void;
  nextLabel?: string;
};

export function StepPage({ title, children, ...nav }: Props & { title: string; children: ReactNode }) {
  const section = useRef<HTMLElement>(null);
  const [showTopNav, setShowTopNav] = useState(false);

  useLayoutEffect(() => {
    const page = section.current!;
    // Each step mounts a fresh page, including when leaving via the footer.
    if (document.scrollingElement) document.scrollingElement.scrollTop = 0;
    const measure = () => {
      // Measure from the top of the document, independent of the current scroll position.
      setShowTopNav(page.getBoundingClientRect().bottom + window.scrollY > window.innerHeight);
    };
    measure();
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    observer?.observe(page);
    window.addEventListener("resize", measure);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, []);

  return (
    <section className="step-body" ref={section}>
      <div className="step-heading">
        <h2>{title}</h2>
        {showTopNav && <StepNav {...nav} />}
      </div>
      {children}
      <StepNav {...nav} />
    </section>
  );
}

function StepNav({ canBack, canNext, onBack, onNext, nextLabel }: Props) {
  const t = useT();
  return (
    <div className="step-nav">
      <button type="button" className="btn" disabled={!canBack} onClick={onBack}>
        {t("nav.back")}
      </button>
      <button type="button" className="btn primary" disabled={!canNext} onClick={onNext}>
        {nextLabel ?? t("nav.next")}
      </button>
    </div>
  );
}
