import { useEffect, useRef } from 'react';

// For a panel that replaces the button that opens it, such as "Are you sure?":
// moves the focus into the panel, and back to the button when it closes.
export function usePanelFocus(open) {
  const panelRef = useRef(null);
  const buttonRef = useRef(null);
  const wasOpen = useRef(open);

  useEffect(() => {
    if (wasOpen.current !== open) {
      wasOpen.current = open;
      (open ? panelRef : buttonRef).current?.focus();
    }
  }, [open]);

  return { panelRef, buttonRef };
}
