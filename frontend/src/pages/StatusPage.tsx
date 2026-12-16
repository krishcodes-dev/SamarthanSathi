import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { RefreshCw, Search } from 'lucide-react';
import api, { type StatusLookup } from '../api/client';
import LoadingSpinner from '../components/LoadingSpinner';
import PublicLayout from '../components/PublicLayout';
import RelativeTime from '../components/RelativeTime';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';

type Result = { code: string; data?: StatusLookup; error?: string; checkedAt: Date };

// "14:05": when this page last asked, in the visitor's own clock. Says the answer is a snapshot.
const clockTime = (d: Date) =>
    d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

/** Where one report stands. No timer: a Refresh button, and a refetch on coming back to the tab. */
function ReportStatus({ code }: { code: string }) {
    const [result, setResult] = useState<Result | null>(null);
    const [refreshing, setRefreshing] = useState(false);
    const fetchStatus = useCallback(
        () =>
            api.getStatus(code).then(
                (data) => setResult({ code, data, checkedAt: new Date() }),
                (e: Error) => setResult({ code, error: e.message, checkedAt: new Date() }),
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
            <div role="alert" className="notice flex-wrap items-center notice-danger text-danger">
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
            <p className="text-sm text-muted">
                Report{' '}
                <span className="font-mono font-semibold tabular-nums text-fg">{data.code}</span>
            </p>
            {data.merged_note && <p className="mt-3 text-sm text-fg">{data.merged_note}</p>}
            <p id="status-sentence" role="status" className="mt-2 text-2xl font-bold text-fg">
                {data.sentence}
            </p>
            <p className="mt-1 text-sm text-muted">
                Last changed <RelativeTime iso={data.status_changed_at} />
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-3">
                <button onClick={refresh} disabled={refreshing} className="btn-secondary">
                    <RefreshCw
                        size={16}
                        aria-hidden="true"
                        className={refreshing ? 'animate-spin' : undefined}
                    />
                    Refresh
                </button>
                {/* A snapshot, not live tracking: it changes only when asked again. */}
                <span className="text-sm tabular-nums text-muted">
                    Checked at {clockTime(current.checkedAt)}
                </span>
            </div>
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
        <PublicLayout>
            <div className="space-y-6">
                <div>
                    <h1 className="text-3xl font-bold text-fg">Check a report</h1>
                    <p className="mt-2 text-muted">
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
                            className="field min-h-11 font-mono uppercase placeholder:font-sans placeholder:normal-case"
                        />
                    </div>
                    <button type="submit" disabled={!typed.trim()} className="btn-primary min-h-11">
                        <Search size={16} aria-hidden="true" /> Check
                    </button>
                </form>

                <p className="text-sm text-fg">
                    Need help?{' '}
                    <Link to="/report" className="link">
                        Report a need
                    </Link>
                </p>
            </div>
        </PublicLayout>
    );
}
