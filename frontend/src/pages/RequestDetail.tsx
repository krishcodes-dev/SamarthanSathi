import { useCallback, useEffect, useState } from 'react';
import { useLocation, useParams } from 'react-router-dom';
import type { CrisisRequest } from '../api/client';
import AppShell from '../components/AppShell';
import RequestPanel from '../components/RequestPanel';
import useLiveEvents from '../utils/useLiveEvents';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';

/**
 * A request on a page of its own: linked from everywhere, and where a row opens below 768 px. The
 * same RequestPanel as the workspace's detail pane; this page owns its live stream and reloads the
 * panel when an event names the request, when a stream opens (events sent while none was open were
 * missed) and on coming back to the tab.
 */
export default function RequestDetail() {
    const { id = '' } = useParams();
    const [request, setRequest] = useState<CrisisRequest | null>(null);
    const [refresh, setRefresh] = useState(0);
    const reload = useCallback(() => setRefresh((n) => n + 1), []);
    useRefetchOnReturn(reload);
    useLiveEvents(
        useCallback(
            (event) => {
                if (event.kind === 'request_changed' && event.id === id) reload();
            },
            [id, reload],
        ),
        reload,
    );

    // Arrived from Find by code: focus starts on the page's heading
    const { state } = useLocation();
    const focusHeading = (state as { focusHeading?: boolean } | null)?.focusHeading;
    useEffect(() => {
        if (focusHeading) document.getElementById('page-title')?.focus();
    }, [focusHeading, id]);

    const shown = request?.id === id ? request : null;
    const need = shown?.extraction?.need_type;
    const title = shown
        ? `${need ? need[0].toUpperCase() + need.slice(1) : 'Request'} request`
        : 'Request';
    usePageTitle(title);

    return (
        <AppShell
            title={title}
            narrow
            note={false}
            back="/dashboard"
            backLabel="Back to the dashboard"
            subtitle={
                shown && (
                    <>
                        Reference{' '}
                        <span className="font-mono font-semibold">{shown.reference_code}</span>
                    </>
                )
            }
        >
            <RequestPanel id={id} refresh={refresh} onLoaded={setRequest} />
        </AppShell>
    );
}
