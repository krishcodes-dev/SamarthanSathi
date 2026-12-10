import { useEffect } from 'react';

/**
 * Calls `refetch` when the tab becomes visible again, so a page shows what other dispatchers did
 * while it was in the background. No timer: a polling tab would keep the free API awake.
 */
export default function useRefetchOnReturn(refetch: () => void) {
    useEffect(() => {
        const onChange = () => {
            if (document.visibilityState === 'visible') refetch();
        };
        document.addEventListener('visibilitychange', onChange);
        return () => document.removeEventListener('visibilitychange', onChange);
    }, [refetch]);
}
