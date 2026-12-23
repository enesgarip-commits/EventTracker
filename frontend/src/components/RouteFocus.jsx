import { useEffect, useRef } from 'react';
import { useLocation, useNavigationType } from 'react-router-dom';

// Moves the focus to the heading of a newly opened page, so screen readers
// read it out and the keyboard continues from there.
export default function RouteFocus() {
  const { pathname } = useLocation();
  const navigationType = useNavigationType();
  const shownPath = useRef(pathname);

  useEffect(() => {
    if (shownPath.current === pathname) {
      return;
    }
    shownPath.current = pathname;
    // Going back keeps the scroll position the browser restores.
    document
      .querySelector('h1')
      ?.focus({ preventScroll: navigationType === 'POP' });
  }, [pathname, navigationType]);

  return null;
}
