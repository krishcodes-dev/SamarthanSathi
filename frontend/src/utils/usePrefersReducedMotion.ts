import { useEffect, useState } from 'react';

const QUERY = '(prefers-reduced-motion: reduce)';

/** Whether the visitor asked for less motion; follows the setting if it changes. */
export default function usePrefersReducedMotion(): boolean {
    const [reduce, setReduce] = useState(() => window.matchMedia?.(QUERY).matches ?? false);
    useEffect(() => {
        const media = window.matchMedia?.(QUERY);
        if (!media) return;
        const onChange = () => setReduce(media.matches);
        media.addEventListener('change', onChange);
        return () => media.removeEventListener('change', onChange);
    }, []);
    return reduce;
}
