import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, RefreshCw, Search } from 'lucide-react';
import api, { type StatusLookup } from '../api/client';
import LoadingSpinner from '../components/LoadingSpinner';
import RelativeTime from '../components/RelativeTime';
import { MERGED_NOTE, STATUS_SENTENCE } from '../utils/reportStatus';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';

type Result = { code: string; data?: StatusLookup; error?: string };

/** Where one report stands. No timer: a Refresh button, and a refetch on coming back to the tab. */
function ReportStatus({ code }: { code: string }) {
    const [result, setResult] = useState<Result | null>(null);
    const [refreshing, setRefreshing] = useState(false);
    const fetchStatus = useCallback(
        () =>
            api.getStatus(code).then(
                (data) => setResult({ code, data }),
                (e: Error) => setResult({ code, error: e.message }),
            ),
        [code],
    );
    useEffect(() => {
        fetchStatus();
    }, [fetchStatus]);
    useRefetchOnReturn(fetchStatus);
    const refresh = () => {
        setRefreshing(true);
        fetchStatus().finally(() => setRefreshing(false));
    };

    // Another code was entered: show nothing of the last one while it loads.
    const current = result?.code === code ? result : null;
    if (!current) {
        return (
            <LoadingSpinner text="Looking it up… (a sleeping server takes about a minute to wake)" />
        );
    }
    if (current.error) {
        return (
            <div
                role="alert"
                className="notice flex-wrap items-center border-red-200 bg-red-50 text-red-700"
            >
                <span className="flex-1">{current.error}</span>
                <button onClick={refresh} disabled={refreshing} className="btn-secondary">
                    Try again
                </button>
            </div>
        );
    }
    const { data } = current;
    if (!data) return null;
    return (
        <section className="card p-5" aria-labelledby="status-sentence">
            <p className="text-sm text-gray-600">
                Report <span className="font-mono font-semibold text-gray-900">{data.code}</span>
            </p>
            {data.merged && <p className="mt-3 text-sm text-gray-700">{MERGED_NOTE}</p>}
            <p
                id="status-sentence"
                role="status"
                className="mt-2 text-2xl font-semibold text-gray-900"
            >
                {STATUS_SENTENCE[data.status]}
            </p>
            <p className="mt-1 text-sm text-gray-600">
                Last changed <RelativeTime iso={data.status_changed_at} />
            </p>
            <button onClick={refresh} disabled={refreshing} className="btn-secondary mt-4">
                <RefreshCw
                    size={16}
                    aria-hidden="true"
                    className={refreshing ? 'animate-spin' : undefined}
                />
                Refresh
            </button>
        </section>
    );
}

/** /status (enter a code) and /status/:code. Public: a reporter has no account. */
export default function StatusPage() {
    const { code } = useParams();
    const navigate = useNavigate();
    const [typed, setTyped] = useState('');
    usePageTitle('Check a report');

    const lookUp = (e: FormEvent) => {
        e.preventDefault();
        const value = typed.trim();
        if (!value) return;
        setTyped('');
        navigate(`/status/${encodeURIComponent(value)}`);
    };

    return (
        <main className="mx-auto max-w-xl space-y-6 px-4 py-6">
            <div>
                <Link to="/" className="btn-ghost -ml-3 px-3">
                    <ArrowLeft size={18} aria-hidden="true" /> Home
                </Link>
                <h1 className="mt-2 text-2xl font-semibold text-gray-900">Check a report</h1>
                <p className="mt-1 text-sm text-gray-600">
                    Enter the reference code you were given when you sent your report.
                </p>
            </div>

            {code && <ReportStatus code={code} />}

            <form onSubmit={lookUp} className="flex flex-wrap items-end gap-2">
                <div className="min-w-0 flex-1">
                    <label htmlFor="status-code" className="label">
                        {code ? 'Check another code' : 'Reference code'}
                    </label>
                    <input
                        id="status-code"
                        value={typed}
                        onChange={(e) => setTyped(e.target.value)}
                        placeholder="E.g. K7M2-9QXA"
                        autoComplete="off"
                        autoCapitalize="characters"
                        spellCheck={false}
                        className="field min-h-11 font-mono uppercase"
                    />
                </div>
                <button type="submit" disabled={!typed.trim()} className="btn-primary min-h-11">
                    <Search size={16} aria-hidden="true" /> Check
                </button>
            </form>

            <p className="text-sm text-gray-700">
                Need help?{' '}
                <Link to="/report" className="font-medium text-blue-700 underline">
                    Report a need
                </Link>
            </p>
        </main>
    );
}
