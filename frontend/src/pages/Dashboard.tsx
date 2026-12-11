import { useCallback, useEffect, useMemo, useState } from 'react';
import ErrorBoundary from '../components/ErrorBoundary';
import NotificationToast from '../components/NotificationToast';
import RequestCard from '../components/RequestCard';
import LoadingSkeleton from '../components/LoadingSkeleton';
import CreateRequestForm from '../components/CreateRequestForm';
import EmptyState from '../components/EmptyState';
import useStore from '../store/useStore';
import useSession from '../store/useSession';
import AccountMenu from '../components/AccountMenu';
import {
    ArrowLeft,
    Info,
    AlertTriangle,
    Loader2,
    Plus,
    RefreshCw,
    Settings,
    X,
} from 'lucide-react';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';
import useLiveEvents from '../utils/useLiveEvents';
import throttle from '../utils/throttle';
import { Link } from 'react-router-dom';

// Live updates refetch the queue at most this often: a burst of events (a dispatch announces the
// request and the resource; several dispatchers at work) costs one or two requests, not dozens.
export const LIVE_QUEUE_REFETCH_MS = 2_000;

export default function Dashboard() {
    const { requests, fetchQueue, connectBackend, loading, error, backendStatus } = useStore();
    const online = backendStatus === 'online';
    const isAdmin = useSession((s) => s.user?.role === 'admin');

    const connect = async () => {
        if (await connectBackend()) fetchQueue();
    };

    const [showDemoForm, setShowDemoForm] = useState(false);
    usePageTitle('Dispatcher dashboard');

    // Wait for the server (it may be waking up), then load the queue.
    useEffect(() => {
        connectBackend().then((ok) => {
            if (ok) fetchQueue();
        });
    }, [connectBackend, fetchQueue]); // store actions: stable, so this runs once

    // Back on the tab: show what changed meanwhile. A card with an open feedback form stays
    // (`held` in the store) even if its request has left the queue.
    useRefetchOnReturn(
        useCallback(() => {
            if (useStore.getState().backendStatus === 'online') fetchQueue();
        }, [fetchQueue]),
    );

    // Another dispatcher changed something: refetch the same way, so held cards stay. Resource
    // events don't change the queue. A stream opening refetches too (through the same throttle):
    // anything sent while no stream was open was missed.
    const liveRefetch = useMemo(
        () =>
            throttle(() => {
                if (useStore.getState().backendStatus === 'online') fetchQueue();
            }, LIVE_QUEUE_REFETCH_MS),
        [fetchQueue],
    );
    useEffect(() => liveRefetch.cancel, [liveRefetch]);
    useLiveEvents(
        useCallback(
            (event) => {
                if (event.kind !== 'resource_changed') liveRefetch();
            },
            [liveRefetch],
        ),
        liveRefetch,
    );

    // Escape closes the report form.
    useEffect(() => {
        if (!showDemoForm) return;
        const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setShowDemoForm(false);
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [showDemoForm]);

    const status = {
        checking: ['bg-amber-400', 'Connecting'],
        waking: ['bg-amber-400', 'Connecting'],
        online: ['bg-green-600', 'Online'],
        offline: ['bg-red-600', 'Offline'],
    }[backendStatus];

    return (
        <ErrorBoundary>
            <NotificationToast />

            <header className="border-b border-gray-200 bg-white">
                <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3">
                    <div className="flex items-center gap-2">
                        <Link to="/" className="btn-ghost -ml-3 px-3" aria-label="Home">
                            <ArrowLeft size={20} aria-hidden="true" />
                        </Link>
                        <div>
                            <h1 className="text-lg font-semibold text-gray-900">
                                Dispatcher dashboard
                            </h1>
                            <p className="flex items-center gap-1.5 text-xs text-gray-600">
                                <span
                                    className={`h-2 w-2 rounded-full ${status[0]}`}
                                    aria-hidden="true"
                                />
                                {status[1]}
                            </p>
                        </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                        {isAdmin && (
                            <Link to="/admin" className="btn-ghost">
                                <Settings size={16} aria-hidden="true" /> Admin
                            </Link>
                        )}
                        <button onClick={() => setShowDemoForm(true)} className="btn-secondary">
                            <Plus size={16} aria-hidden="true" /> New report
                        </button>
                        <button
                            onClick={() => fetchQueue()}
                            disabled={loading.queue || !online}
                            className="btn-primary"
                        >
                            <RefreshCw
                                size={16}
                                aria-hidden="true"
                                className={loading.queue ? 'animate-spin' : undefined}
                            />
                            Refresh
                        </button>
                        <AccountMenu />
                    </div>
                </div>
            </header>

            <main className="mx-auto max-w-5xl px-4 py-6">
                {showDemoForm && (
                    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4">
                        <div
                            role="dialog"
                            aria-modal="true"
                            aria-labelledby="report-title"
                            className="card max-h-[90vh] w-full max-w-lg overflow-y-auto p-6"
                        >
                            <div className="mb-4 flex items-center justify-between">
                                <h2 id="report-title" className="text-lg font-semibold">
                                    New report
                                </h2>
                                <button
                                    onClick={() => setShowDemoForm(false)}
                                    className="btn-ghost -mr-3"
                                    aria-label="Close"
                                >
                                    <X size={20} aria-hidden="true" />
                                </button>
                            </div>
                            <p className="notice mb-4 border-blue-100 bg-blue-50 text-blue-900">
                                <Info size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                                Stands in for a citizen's SOS message: the text goes through the
                                same pipeline.
                            </p>
                            <CreateRequestForm
                                onSuccess={() => {
                                    setShowDemoForm(false);
                                    fetchQueue();
                                }}
                            />
                        </div>
                    </div>
                )}

                {/* The free server is asleep: say so calmly while it wakes */}
                {backendStatus === 'waking' && (
                    <div
                        role="status"
                        className="notice mb-6 border-blue-100 bg-blue-50 text-blue-900"
                    >
                        <Loader2
                            size={18}
                            className="mt-0.5 shrink-0 animate-spin"
                            aria-hidden="true"
                        />
                        <span>
                            <strong>Waking the server…</strong> This demo runs on a free server that
                            sleeps when idle and takes about a minute to wake. The queue loads as
                            soon as it answers.
                        </span>
                    </div>
                )}

                {/* Once every retry has failed */}
                {backendStatus === 'offline' && (
                    <div
                        role="alert"
                        className="notice mb-6 flex-wrap items-center border-red-200 bg-red-50 text-red-700"
                    >
                        <AlertTriangle size={18} aria-hidden="true" />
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
                    <div
                        role="alert"
                        className="notice mb-6 flex-wrap items-center border-red-200 bg-red-50 text-red-700"
                    >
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

                {!loading.queue && requests.length === 0 && online && !error.queue && (
                    <EmptyState
                        title="No open requests"
                        message="The queue is empty. New reports appear here, most urgent first."
                        action={
                            <button onClick={() => setShowDemoForm(true)} className="btn-primary">
                                Make a test report
                            </button>
                        }
                    />
                )}

                {requests.length > 0 && (
                    <section aria-labelledby="queue-title">
                        <div className="mb-3 flex items-baseline justify-between">
                            <h2 id="queue-title" className="text-lg font-semibold text-gray-900">
                                Open requests ({requests.length})
                            </h2>
                            <span className="text-xs text-gray-600">Most urgent first</span>
                        </div>
                        <div className="space-y-4">
                            {requests.map((request) => (
                                <RequestCard key={request.id} request={request} />
                            ))}
                        </div>
                    </section>
                )}
            </main>
        </ErrorBoundary>
    );
}
