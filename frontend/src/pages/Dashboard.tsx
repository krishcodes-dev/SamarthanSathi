import { useEffect, useState } from 'react';
import ErrorBoundary from '../components/ErrorBoundary';
import NotificationToast from '../components/NotificationToast';
import RequestCard from '../components/RequestCard';
import LoadingSkeleton from '../components/LoadingSkeleton';
import CreateRequestForm from '../components/CreateRequestForm';
import EmptyState from '../components/EmptyState';
import useStore from '../store/useStore';
import { ArrowLeft, Info, AlertTriangle, Loader2 } from 'lucide-react';
import { Link } from 'react-router-dom';

export default function Dashboard() {
    const { requests, fetchQueue, connectBackend, loading, error, backendStatus } = useStore();
    const online = backendStatus === 'online';

    const connect = async () => {
        if (await connectBackend()) fetchQueue();
    };

    const [showDemoForm, setShowDemoForm] = useState(false);

    // Wait for the server (it may be waking up), then load the queue.
    useEffect(() => {
        connectBackend().then((ok) => {
            if (ok) fetchQueue();
        });
    }, [connectBackend, fetchQueue]); // store actions: stable, so this runs once

    return (
        <ErrorBoundary>
            <div className="min-h-screen bg-gray-50">
                {/* Notification toasts */}
                <NotificationToast />

                {/* Header */}
                <header className="bg-white border-b border-gray-200 sticky top-0 z-40">
                    <div className="max-w-7xl mx-auto px-4 py-4">
                        <div className="flex items-center justify-between">
                            <div className="flex items-center gap-4">
                                <Link
                                    to="/"
                                    className="text-gray-500 hover:text-gray-900 transition-colors"
                                >
                                    <ArrowLeft size={20} />
                                </Link>
                                <div>
                                    <h1 className="text-xl font-bold text-gray-900 flex items-center gap-2">
                                        SamarthanSathi{' '}
                                        <span className="text-xs px-2 py-0.5 bg-blue-100 text-blue-700 rounded-full">
                                            LIVE
                                        </span>
                                    </h1>
                                    <p className="text-sm text-gray-500">
                                        Crisis Dispatcher Dashboard
                                    </p>
                                </div>
                            </div>

                            {/* Connection status and refresh button */}
                            <div className="flex items-center gap-3">
                                <div className="hidden md:flex items-center gap-2 mr-2">
                                    <div
                                        className={`w-2 h-2 rounded-full ${
                                            online
                                                ? 'bg-green-500'
                                                : backendStatus === 'offline'
                                                  ? 'bg-red-500'
                                                  : 'bg-amber-400'
                                        }`}
                                    ></div>
                                    <span className="text-xs text-gray-500 font-medium">
                                        {online
                                            ? 'SYSTEM ONLINE'
                                            : backendStatus === 'offline'
                                              ? 'OFFLINE'
                                              : 'CONNECTING'}
                                    </span>
                                </div>

                                <button
                                    onClick={() => setShowDemoForm(true)}
                                    className="px-3 py-1.5 bg-white text-gray-700 rounded-md hover:bg-gray-50 border border-gray-200 text-sm font-medium transition-colors"
                                >
                                    Simulate Request
                                </button>

                                <button
                                    onClick={() => fetchQueue()}
                                    disabled={loading.queue}
                                    className="px-3 py-1.5 bg-gray-900 text-white rounded-md hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed text-sm font-medium transition-all active:scale-95 shadow-sm"
                                >
                                    {loading.queue ? 'Syncing...' : 'Refresh'}
                                </button>
                            </div>
                        </div>
                    </div>
                </header>

                {/* Main content */}
                <main className="max-w-5xl mx-auto px-4 py-8">
                    {/* Demo Mode: Simulation Modal */}
                    {showDemoForm && (
                        <div className="fixed inset-0 bg-black/50 backdrop-blur-sm flex items-center justify-center z-50">
                            <div className="bg-white rounded-xl shadow-2xl p-6 max-w-lg w-full max-h-[90vh] overflow-y-auto border border-gray-200">
                                <div className="flex justify-between items-center mb-6">
                                    <h2 className="text-lg font-bold text-gray-900">
                                        Simulate Incoming Request
                                    </h2>
                                    <button
                                        onClick={() => setShowDemoForm(false)}
                                        className="text-gray-400 hover:text-gray-600"
                                    >
                                        ✕
                                    </button>
                                </div>
                                <div className="bg-blue-50 border border-blue-100 p-4 rounded-lg mb-6 text-sm text-blue-800 flex items-start gap-2">
                                    <Info size={18} className="mt-0.5 shrink-0" />
                                    <span>
                                        This form stands in for a citizen's SOS message: the text
                                        goes through the same pipeline.
                                    </span>
                                </div>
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
                            className="bg-blue-50 border border-blue-100 text-blue-800 px-4 py-3 rounded-lg mb-6 text-sm flex items-start gap-2"
                        >
                            <Loader2 size={18} className="animate-spin mt-0.5 shrink-0" />
                            <span>
                                <strong>Waking the server…</strong> This demo runs on a free server
                                that sleeps when idle and takes about a minute to wake. The queue
                                loads as soon as it answers.
                            </span>
                        </div>
                    )}

                    {/* Backend disconnected warning, once every retry has failed */}
                    {backendStatus === 'offline' && (
                        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg mb-6 text-sm flex items-center gap-2">
                            <AlertTriangle size={18} />
                            <span>
                                <strong>Backend Unreachable</strong> • Cannot connect to the server
                            </span>
                            <button
                                onClick={connect}
                                className="ml-auto px-3 py-1 bg-white border border-red-200 rounded-md hover:bg-red-100 font-medium"
                            >
                                Try again
                            </button>
                        </div>
                    )}

                    {/* Queue error */}
                    {error.queue && (
                        <div className="bg-orange-50 border border-orange-200 text-orange-800 px-4 py-3 rounded-lg mb-6 text-sm">
                            <strong>Error loading queue:</strong> {error.queue}
                        </div>
                    )}

                    {/* Loading state */}
                    {loading.queue && requests.length === 0 && (
                        <div className="space-y-4">
                            <LoadingSkeleton />
                            <LoadingSkeleton />
                            <LoadingSkeleton />
                        </div>
                    )}

                    {/* Empty state */}
                    {!loading.queue && requests.length === 0 && online && (
                        <EmptyState
                            title="All Clear"
                            message="No pending crisis requests in the queue. System is standing by."
                            action={
                                <button
                                    onClick={() => fetchQueue()}
                                    className="mt-4 px-4 py-2 bg-gray-900 text-white rounded-md hover:bg-gray-800 text-sm"
                                >
                                    Check for new requests
                                </button>
                            }
                        />
                    )}

                    {/* Request queue */}
                    {requests.length > 0 && (
                        <div>
                            <div className="mb-4 flex items-center justify-between">
                                <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wider">
                                    Active Crisis Queue ({requests.length})
                                </h2>
                                <div className="flex items-center gap-2">
                                    <span className="text-xs text-gray-400">Sorted by urgency</span>
                                </div>
                            </div>

                            <div className="space-y-3">
                                {requests.map((request) => (
                                    <RequestCard key={request.id} request={request} />
                                ))}
                            </div>
                        </div>
                    )}
                </main>

                {/* Footer */}
                <footer className="py-8 text-center text-xs text-gray-400">
                    <p>SamarthanSathi • Crisis request triage prototype</p>
                </footer>
            </div>
        </ErrorBoundary>
    );
}
