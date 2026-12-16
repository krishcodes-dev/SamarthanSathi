import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import type { CrisisRequest } from '../api/client';
import {
    AlertTriangle,
    ArrowLeft,
    Info,
    List,
    Map as MapIcon,
    Plus,
    RefreshCw,
} from 'lucide-react';
import type { QueueItem, RequestStatus } from '../api/client';
import AppShell from '../components/AppShell';
import CreateRequestForm from '../components/CreateRequestForm';
import Dialog from '../components/Dialog';
import EmptyState from '../components/EmptyState';
import ErrorBoundary from '../components/ErrorBoundary';
import FindByCode from '../components/FindByCode';
import LoadingSkeleton from '../components/LoadingSkeleton';
import QueueList from '../components/QueueList';
import QueueMap from '../components/QueueMap';
import RequestPanel from '../components/RequestPanel';
import UrgencyBadge from '../components/UrgencyBadge';
import WakingNotice from '../components/WakingNotice';
import useStore from '../store/useStore';
import { isOpen } from '../utils/lifecycle';
import { storedPlace } from '../utils/map';
import { statusStyle } from '../utils/status';
import { timeAgo } from '../utils/time';
import throttle from '../utils/throttle';
import { levelCode, urgencyStyle, type LevelCode } from '../utils/urgency';
import useLiveEvents, { LIVE_REFETCH_MS } from '../utils/useLiveEvents';
import useLiveHealth from '../utils/useLiveHealth';
import useMinWidth from '../utils/useMinWidth';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';

// The workspace's layout breakpoints (ADR 0037's AppShell widths): side by side from WIDE_PX,
// one view at a time from MEDIUM_PX, and the request on its own page below that.
const WIDE_PX = 1280;
const MEDIUM_PX = 768;
const LEVELS: LevelCode[] = ['U1', 'U2', 'U3', 'U4', 'U5'];

const clock = (ms: number) =>
    new Date(ms).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });

/**
 * The dispatcher workspace (gameplan 9.7): the queue, and the selected request beside it. The
 * selection, filters and view live in the URL (?request, ?status, ?urgency), so a refresh or Back
 * keeps them. Selection is by id: a refetch never changes it, never moves focus and never scrolls
 * the list (rows are keyed by id; the browser's scroll anchoring keeps the list still).
 */
// Said beside the queue: the reset leaves sample reports in it (ADR 0039), so nobody mistakes
// them for real ones.
export const SAMPLE_NOTE =
    'The queue starts with a few sample reports after each daily demo reset.';

export default function Dashboard() {
    const { requests, fetchQueue, connectBackend, loading, error, backendStatus, held } =
        useStore();
    const arrivals = useStore((s) => s.arrivals);
    const arrivedAt = useStore((s) => s.arrivedAt);
    const loadedAt = useStore((s) => s.queueLoadedAt);
    const online = backendStatus === 'online';
    const { paused } = useLiveHealth();
    const wide = useMinWidth(WIDE_PX);
    const medium = useMinWidth(MEDIUM_PX);
    const navigate = useNavigate();
    const [params, setParams] = useSearchParams();
    const selectedId = params.get('request');
    const statusFilter = params.get('status') as RequestStatus | null;
    const urgencyFilter = params.get('urgency') as LevelCode | null;
    const mapView = params.get('view') === 'map';
    const showResources = params.get('resources') !== 'hide';
    // From WIDE_PX the map view puts the list beside the map, in the pane's place.
    const besideMap = wide && mapView;
    // On the map, a request is chosen first (its card shows over the map), then opened.
    const [pinned, setPinned] = useState<string | null>(null);
    // The map's resource pins refetch when this changes (a resource_changed event).
    const [resourcesVersion, setResourcesVersion] = useState(0);

    const [showDemoForm, setShowDemoForm] = useState(false);
    // The open request's panel reloads when this changes: the page's one live stream drives it.
    const [panelRefresh, setPanelRefresh] = useState(0);
    const [loadedRequest, setLoadedRequest] = useState<CrisisRequest | null>(null);
    usePageTitle('Dispatcher dashboard');

    const connect = async () => {
        if (await connectBackend()) fetchQueue();
    };

    // Wait for the server (it may be waking up), then load the queue.
    useEffect(() => {
        connectBackend().then((ok) => {
            if (ok) fetchQueue();
        });
    }, [connectBackend, fetchQueue]); // store actions: stable, so this runs once

    // Back on the tab: show what changed meanwhile. A request with an open feedback form stays
    // (`held` in the store) even if it has left the queue.
    useRefetchOnReturn(
        useCallback(() => {
            if (useStore.getState().backendStatus === 'online') fetchQueue();
            setPanelRefresh((n) => n + 1);
        }, [fetchQueue]),
    );

    // Another dispatcher changed something: refetch the same way, so held requests stay. Resource
    // events don't change the queue. A stream opening refetches too (through the same throttle):
    // anything sent while no stream was open was missed.
    const liveRefetch = useMemo(
        () =>
            throttle(() => {
                if (useStore.getState().backendStatus === 'online') fetchQueue();
            }, LIVE_REFETCH_MS),
        [fetchQueue],
    );
    useEffect(() => liveRefetch.cancel, [liveRefetch]);
    // The open request reloads when an event names it, or a resource changes (its matches' stock),
    // throttled the same way.
    const panelReload = useMemo(
        () => throttle(() => setPanelRefresh((n) => n + 1), LIVE_REFETCH_MS),
        [],
    );
    useEffect(() => panelReload.cancel, [panelReload]);
    // The map's resources, the same way: redrawn in place, never by remounting the map.
    const resourceReload = useMemo(
        () => throttle(() => setResourcesVersion((n) => n + 1), LIVE_REFETCH_MS),
        [],
    );
    useEffect(() => resourceReload.cancel, [resourceReload]);
    useLiveEvents(
        useCallback(
            (event) => {
                if (event.kind !== 'resource_changed') liveRefetch();
                else resourceReload();
                if (event.kind === 'resource_changed' || event.id === selectedId) panelReload();
            },
            [liveRefetch, panelReload, resourceReload, selectedId],
        ),
        useCallback(() => {
            liveRefetch();
            panelReload();
            resourceReload();
        }, [liveRefetch, panelReload, resourceReload]),
    );

    /** Change some URL parameters, keeping the rest. `push` makes it a step Back can undo. */
    const setParam = (changes: Record<string, string | null>, push = false) =>
        setParams(
            (current) => {
                const next = new URLSearchParams(current);
                for (const [key, value] of Object.entries(changes))
                    if (value) next.set(key, value);
                    else next.delete(key);
                return next;
            },
            { replace: !push },
        );

    // Opening a request: beside the queue from WIDE_PX, in place of it from MEDIUM_PX (focus
    // goes to it there, as the queue is gone), on its own page below.
    const open = (id: string) => {
        if (!medium) return navigate(`/requests/${id}`);
        setParam({ request: id }, true);
        if (!wide) requestAnimationFrame(() => document.getElementById('detail-title')?.focus());
    };

    // Found by code: in the pane from WIDE_PX, on its own page below; focus on its heading, once
    // the pane shows that request.
    const focusFound = useRef<string | null>(null);
    const found = (id: string) => {
        if (!wide) return navigate(`/requests/${id}`, { state: { focusHeading: true } });
        // Already open: the selection doesn't change, so focus its heading now
        if (id === selectedId) return document.getElementById('detail-title')?.focus();
        setParam({ request: id }, true);
        focusFound.current = id;
    };
    useEffect(() => {
        if (!selectedId || focusFound.current !== selectedId) return;
        focusFound.current = null;
        document.getElementById('detail-title')?.focus();
    }, [selectedId]);

    // Beside the map, a row shows its request on the map (its card), as a pin does; one with no
    // place on the map opens at once. The pane goes back to the map if a request was open there.
    const pick = (id: string) => {
        const row = requests.find((r) => r.id === id);
        if (!storedPlace(row?.extraction)) return open(id);
        setPinned(id);
        if (selectedId) setParam({ request: null }, true);
    };

    // The filters work over the loaded rows only; their counts say so.
    const shown = requests.filter(
        (r) =>
            (!statusFilter || r.status === statusFilter) &&
            (!urgencyFilter || levelCode(r.urgency_level) === urgencyFilter),
    );
    const statuses = [...new Set([...requests.map((r) => r.status), statusFilter ?? 'new'])];
    const count = (match: (r: QueueItem) => boolean) => requests.filter(match).length;
    const code =
        requests.find((r) => r.id === selectedId)?.reference_code ??
        (loadedRequest?.id === selectedId ? loadedRequest?.reference_code : undefined);
    const queueLoadedOnce = loadedAt !== null;
    const stale = paused || !!error.queue || backendStatus === 'offline';

    const status = {
        checking: ['bg-warning', 'Connecting'],
        waking: ['bg-warning', 'Connecting'],
        online: ['bg-success', 'Online'],
        offline: ['bg-danger', 'Offline'],
    }[backendStatus];

    // A control in the queue's one row of controls. Its default option names it ("All statuses"),
    // so the label is for screen readers only, with "in this list" (the counts are of the loaded
    // rows only; the caption below gives the total). Fixed widths, so the row stays on one line
    // from WIDE_PX whatever the options (open, they show in full): 148 px beside the pane up to
    // 1440, 176 px above it and from 768; below 768 the two share a row of their own.
    const filter = (
        id: string,
        label: string,
        all: string,
        value: string,
        onChange: (value: string) => void,
        options: [string, string][],
    ) => (
        <span className="min-w-0 flex-1 md:flex-none">
            <label htmlFor={id} className="sr-only">
                {label}, in this list
            </label>
            <select
                id={id}
                className="field min-h-8 w-full truncate py-0.5 pl-2 pr-7 md:w-44 md:text-sm xl:w-[148px] min-[1440px]:w-44"
                value={value}
                onChange={(e) => onChange(e.target.value)}
            >
                <option value="">{all}</option>
                {options.map(([v, text]) => (
                    <option key={v} value={v}>
                        {text}
                    </option>
                ))}
            </select>
        </span>
    );

    const emptyQueue = (
        <EmptyState
            title="No open requests"
            message="The queue is empty. New reports appear here, most urgent first."
            action={
                <button onClick={() => setShowDemoForm(true)} className="btn-primary">
                    Make a test report
                </button>
            }
        />
    );

    // The queue map: in the queue's column below WIDE_PX, in the pane's place from it.
    const map = (
        <QueueMap
            rows={shown}
            selectedId={pinned}
            heldIds={held}
            onSelect={setPinned}
            onOpen={open}
            showResources={showResources}
            onShowResources={(on) => setParam({ resources: on ? null : 'hide' })}
            resourcesVersion={resourcesVersion}
            beside={wide}
            empty={
                requests.length === 0
                    ? 'No open requests'
                    : shown.length === 0
                      ? 'Nothing in this list matches the filters'
                      : null
            }
        />
    );

    const queue = (
        <section aria-labelledby="queue-title" className="min-w-0 space-y-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="queue-title" className="text-base font-semibold text-fg">
                    Open requests
                </h2>
                <span className="text-xs text-muted">Most urgent first</span>
            </div>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
                <div
                    role="group"
                    aria-label="Show the queue as"
                    className="inline-flex rounded-lg border border-control p-0.5"
                >
                    {(
                        [
                            ['', 'List', List],
                            ['map', 'Map', MapIcon],
                        ] as const
                    ).map(([value, label, Icon]) => {
                        const pressed = mapView === (value === 'map');
                        return (
                            <button
                                key={label}
                                type="button"
                                aria-pressed={pressed}
                                onClick={() => setParam({ view: value })}
                                className={`inline-flex min-h-8 items-center gap-1.5 rounded-md px-2.5 text-sm font-medium ${
                                    pressed ? 'bg-fg/10 text-fg' : 'text-muted hover:text-fg'
                                }`}
                            >
                                <Icon size={14} aria-hidden="true" />
                                {label}
                            </button>
                        );
                    })}
                </div>
                <div className="flex w-full gap-2 md:contents">
                    {filter(
                        'filter-status',
                        'Status',
                        'All statuses',
                        statusFilter ?? '',
                        (v) => setParam({ status: v }),
                        statuses.map((st) => [
                            st,
                            `${statusStyle(st).label} (${count((r) => r.status === st)})`,
                        ]),
                    )}
                    {filter(
                        'filter-urgency',
                        'Urgency',
                        'All urgencies',
                        urgencyFilter ?? '',
                        (v) => setParam({ urgency: v }),
                        LEVELS.map((lc) => [
                            lc,
                            `${urgencyStyle(lc).label} (${count((r) => levelCode(r.urgency_level) === lc)})`,
                        ]),
                    )}
                </div>
            </div>
            <p className="text-xs text-muted">
                Showing {shown.length} of {requests.length} requests in this list
                <span className="block">{SAMPLE_NOTE}</span>
            </p>
            {/* One polite announcement per load, never one per event */}
            <p
                role="status"
                data-testid="queue-announcer"
                className={arrivals ? 'text-sm font-medium text-fg' : 'sr-only'}
            >
                {arrivals ? `${arrivals} new request${arrivals === 1 ? '' : 's'}` : ''}
            </p>
            {stale && requests.length > 0 && (
                <p className="notice notice-warning">
                    <AlertTriangle
                        size={16}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0 text-warning"
                    />
                    {paused
                        ? 'Live updates are paused: this list may be out of date.'
                        : 'The last refresh failed: this list may be out of date.'}
                </p>
            )}
            {shown.length === 0 && requests.length > 0 && (
                <p className="rounded-lg bg-elevated p-4 text-center text-sm text-muted">
                    Nothing in this list matches the filters.
                </p>
            )}
            {mapView && !wide ? (
                map
            ) : requests.length === 0 ? (
                emptyQueue
            ) : (
                <div className="xl:max-h-[calc(100vh-14rem)] xl:overflow-y-auto xl:pr-1">
                    <QueueList
                        rows={shown}
                        selectedId={besideMap ? (selectedId ?? pinned) : selectedId}
                        heldIds={held}
                        onOpen={besideMap ? pick : open}
                        arrivedAt={arrivedAt}
                    />
                </div>
            )}
        </section>
    );

    // Nothing selected (from WIDE_PX, where the pane shows): a short overview of this list. It
    // never selects anything by itself; the button does, as a click on the top row would.
    const oldest = shown
        .filter((r) => isOpen(r.status))
        .reduce<string | null>((min, r) => (!min || r.created_at < min ? r.created_at : min), null);
    const overview = (
        <section aria-labelledby="overview-title" className="card space-y-4 p-4 sm:p-5">
            <h3 id="overview-title" className="text-base font-semibold text-fg">
                In this list
            </h3>
            <ul aria-label="Requests by urgency, in this list" className="flex flex-wrap gap-3">
                {LEVELS.map((lc) => (
                    <li key={lc} className="flex items-center gap-1.5">
                        <UrgencyBadge level={lc} small />
                        <span className="text-sm font-semibold tabular-nums text-fg">
                            {shown.filter((r) => levelCode(r.urgency_level) === lc).length}
                        </span>
                    </li>
                ))}
            </ul>
            <p className="text-sm text-muted">
                {oldest ? (
                    <>
                        Oldest open request:{' '}
                        <time dateTime={oldest} className="font-semibold text-fg">
                            {timeAgo(oldest)}
                        </time>
                    </>
                ) : (
                    'No open request in this list.'
                )}
            </p>
            {shown.length > 0 && (
                <div className="flex flex-wrap items-center gap-3">
                    <button type="button" className="btn-primary" onClick={() => open(shown[0].id)}>
                        Open the most urgent
                    </button>
                    <span className="text-xs text-muted">or select a request in the queue</span>
                </div>
            )}
        </section>
    );

    const detail = (
        <section aria-labelledby="detail-title" className="min-w-0 space-y-3">
            <button
                type="button"
                onClick={() => setParam({ request: null }, true)}
                className={`btn-ghost -ml-3 px-3 ${besideMap ? '' : 'xl:hidden'}`}
            >
                <ArrowLeft size={18} aria-hidden="true" />{' '}
                {besideMap ? 'Back to the map' : 'Back to the queue'}
            </button>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="detail-title" tabIndex={-1} className="text-lg font-semibold text-fg">
                    {code ? `Request ${code}` : 'Request'}
                </h2>
                {selectedId && (
                    <Link to={`/requests/${selectedId}`} className="link text-sm">
                        Open its page
                    </Link>
                )}
            </div>
            {selectedId ? (
                <RequestPanel
                    key={selectedId}
                    id={selectedId}
                    nested
                    refresh={panelRefresh}
                    onLoaded={setLoadedRequest}
                    onChanged={() => fetchQueue()}
                />
            ) : (
                overview
            )}
        </section>
    );

    return (
        <ErrorBoundary>
            <AppShell
                title="Dispatcher dashboard"
                note={false}
                wide
                status={
                    // The API's reachability, beside the live stream's state (AppShell).
                    <span className="flex items-center gap-1.5">
                        <span className={`h-2 w-2 rounded-full ${status[0]}`} aria-hidden="true" />
                        {status[1]}
                    </span>
                }
                actions={
                    <>
                        <FindByCode onFound={found} />
                        <span className="flex items-center gap-1">
                            <button
                                type="button"
                                onClick={() => fetchQueue()}
                                disabled={loading.queue || !online}
                                aria-label="Refresh the queue"
                                title="Refresh the queue"
                                className="btn-ghost min-h-10 px-2.5"
                            >
                                <RefreshCw
                                    size={16}
                                    aria-hidden="true"
                                    className={loading.queue ? 'animate-spin' : undefined}
                                />
                            </button>
                            {loadedAt && (
                                <span className="text-xs tabular-nums text-muted">
                                    Updated {clock(loadedAt)}
                                </span>
                            )}
                        </span>
                        <button
                            onClick={() => setShowDemoForm(true)}
                            className="btn-secondary min-h-10"
                        >
                            <Plus size={16} aria-hidden="true" /> New report
                        </button>
                    </>
                }
            >
                {showDemoForm && (
                    <Dialog title="New report" wide onClose={() => setShowDemoForm(false)}>
                        <p className="notice notice-info mb-4">
                            <Info
                                size={16}
                                aria-hidden="true"
                                className="mt-0.5 shrink-0 text-info"
                            />
                            Stands in for a citizen's SOS message: the text goes through the same
                            pipeline.
                        </p>
                        {/* Stays open once sent, to show the report's code. */}
                        <CreateRequestForm onSuccess={() => fetchQueue()} />
                    </Dialog>
                )}

                {/* The free server is asleep: say so calmly while it wakes */}
                {backendStatus === 'waking' && (
                    <div className="card p-4">
                        <WakingNotice then="The queue loads as soon as it answers." />
                    </div>
                )}

                {/* Once every retry has failed: the API itself, not just the live stream */}
                {backendStatus === 'offline' && (
                    <div role="alert" className="notice notice-danger flex-wrap items-center">
                        <AlertTriangle size={18} aria-hidden="true" className="text-danger" />
                        <span className="flex-1">
                            <strong>Backend unreachable.</strong> The server did not answer. Try
                            again in a minute.
                        </span>
                        <button onClick={connect} className="btn-secondary">
                            Try again
                        </button>
                    </div>
                )}

                {error.queue && (
                    <div role="alert" className="notice notice-danger flex-wrap items-center">
                        <span className="flex-1">
                            <strong>Couldn't load the queue.</strong> {error.queue}
                        </span>
                        <button onClick={() => fetchQueue()} className="btn-secondary">
                            Try again
                        </button>
                    </div>
                )}

                {(backendStatus === 'checking' ||
                    backendStatus === 'waking' ||
                    (loading.queue && requests.length === 0)) && (
                    <div className="space-y-4" aria-hidden="true">
                        <LoadingSkeleton />
                        <LoadingSkeleton />
                    </div>
                )}

                {/* Loaded, even if empty: the map still draws the resources then */}
                {(requests.length > 0 ||
                    selectedId ||
                    (!loading.queue && online && !error.queue && queueLoadedOnce)) && (
                    <div className="xl:grid xl:grid-cols-[minmax(0,45fr)_minmax(0,55fr)] xl:items-start xl:gap-6">
                        {/* One view at a time below WIDE_PX: the queue, or the open request */}
                        <div className={selectedId ? 'max-xl:hidden' : undefined}>{queue}</div>
                        <div
                            className={`xl:sticky xl:top-4 xl:max-h-[calc(100vh-2rem)] xl:overflow-y-auto xl:pr-1 ${selectedId ? '' : 'max-xl:hidden'}`}
                        >
                            {besideMap && !selectedId ? map : detail}
                        </div>
                    </div>
                )}
            </AppShell>
        </ErrorBoundary>
    );
}
