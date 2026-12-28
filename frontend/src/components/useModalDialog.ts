import { useLayoutEffect, useRef } from "react";

/** Close before React detaches the dialog so the browser can restore focus. */
export function useModalDialog() {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return ref;
}
