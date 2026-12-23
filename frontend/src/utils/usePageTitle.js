import { useEffect } from 'react';

// The browser tab's title, which screen readers read first on a new page.
export function usePageTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} – EventTracker` : 'EventTracker';
  }, [title]);
}
