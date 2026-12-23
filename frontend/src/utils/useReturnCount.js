import { useEffect, useState } from 'react';

// Counts how often the user came back to this page, for example from another
// tab or app. Use it as an effect dependency to load fresh data.
export function useReturnCount() {
  const [count, setCount] = useState(0);

  useEffect(() => {
    function handleReturn() {
      if (document.visibilityState === 'visible') {
        setCount((n) => n + 1);
      }
    }
    window.addEventListener('focus', handleReturn);
    document.addEventListener('visibilitychange', handleReturn);
    return () => {
      window.removeEventListener('focus', handleReturn);
      document.removeEventListener('visibilitychange', handleReturn);
    };
  }, []);

  return count;
}
