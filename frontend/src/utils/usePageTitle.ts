import { useEffect } from 'react';

/** Sets the tab title for a route: "<page> · SamarthanSathi". */
export default function usePageTitle(page: string) {
    useEffect(() => {
        document.title = `${page} · SamarthanSathi`;
    }, [page]);
}
