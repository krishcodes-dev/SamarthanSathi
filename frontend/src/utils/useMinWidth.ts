import { useEffect, useState } from 'react';

/** Whether the window is at least `px` wide; follows resizes. Without matchMedia, assume wide. */
export default function useMinWidth(px: number): boolean {
    const query = `(min-width: ${px}px)`;
    const [wide, setWide] = useState(() => window.matchMedia?.(query).matches ?? true);
    useEffect(() => {
        const media = window.matchMedia?.(query);
        if (!media) return;
        const onChange = () => setWide(media.matches);
        media.addEventListener('change', onChange);
        return () => media.removeEventListener('change', onChange);
    }, [query]);
    return wide;
}
