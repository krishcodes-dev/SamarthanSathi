import { useCallback, useEffect, useId, useState, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { MapPin, Phone } from 'lucide-react';
import api, { type AuditEvent, type CrisisRequest, type DispatchLogItem } from '../api/client';
import PageHeader from '../components/PageHeader';
import RelativeTime from '../components/RelativeTime';
import RequestActions from '../components/RequestActions';
import ReasoningPanel from '../components/ReasoningPanel';
import UrgencyBadge from '../components/UrgencyBadge';
import LoadingSpinner from '../components/LoadingSpinner';
import { describeEvents } from '../utils/events';
import { statusStyle } from '../utils/status';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';
import useLiveEvents from '../utils/useLiveEvents';

type Loaded = { request: CrisisRequest; dispatches: DispatchLogItem[]; events: AuditEvent[] };

const shortId = (id: string) => id.slice(0, 8);

async function fetchRequest(id: string): Promise<Loaded> {
    const [request, dispatches, events] = await Promise.all([
        api.getRequest(id),
        api.getDispatches(id),
        api.getEvents(id),
    ]);
    return { request, dispatches, events };
}

function Section({ title, children }: { title: string; children: ReactNode }) {
    const titleId = useId();
    return (
        <section className="card p-4 sm:p-5" aria-labelledby={titleId}>
            <h2 id={titleId} className="mb-3 text-base font-semibold text-gray-900">
                {title}
            </h2>
            {children}
        </section>
    );
}

export default function RequestDetail() {
    const { id = '' } = useParams();
    const [data, setData] = useState<Loaded | null>(null);
    const [error, setError] = useState<string | null>(null);

    // The page's data, loaded on arrival, after every action, on "Try again" and on coming back
    // to the tab.
    const load = useCallback(
        () =>
            fetchRequest(id).then(
                (loaded) => {
                    setData(loaded);
                    setError(null);
                },
                (e: Error) => setError(e.message),
            ),
        [id],
    );
    useRefetchOnReturn(load);
    // Someone else changed this request: show it. A stream opening reloads too: anything sent
    // while no stream was open was missed.
    useLiveEvents(
        useCallback(
            (event) => {
                if (event.kind === 'request_changed' && event.id === id) load();
            },
            [id, load],
        ),
        load,
    );

    useEffect(() => {
        fetchRequest(id).then(setData, (e: Error) => setError(e.message));
    }, [id]);

    // Following a link to another request: show nothing of the last one while it loads.
    const current = data?.request.id === id ? data : null;
    const request = current?.request;
    const need = request?.extraction?.need_type;
    const title = request
        ? `${need ? need[0].toUpperCase() + need.slice(1) : 'Request'} request`
        : 'Request';
    usePageTitle(title);

    if (!current) {
        return (
            <>
                <PageHeader title="Request" />
                <main className="mx-auto max-w-3xl px-4 py-6">
                    {error ? (
                        <div
                            role="alert"
                            className="notice flex-wrap items-center border-red-200 bg-red-50 text-red-700"
                        >
                            <span className="flex-1">
                                <strong>Couldn't load this request.</strong> {error}
                            </span>
                            <button onClick={load} className="btn-secondary">
                                Try again
                            </button>
                        </div>
                    ) : (
                        <LoadingSpinner text="Loading the request… (a sleeping server takes about a minute to wake)" />
                    )}
                </main>
            </>
        );
    }

    const { dispatches, events } = current;
    const r = current.request;
    const status = statusStyle(r.status);
    const providers = Object.fromEntries(
        dispatches.map((d) => [d.resource_id, d.resource_provider]),
    );
    const timeline = describeEvents(events, providers);
    const extraction = r.extraction;

    return (
        <>
            <PageHeader title={title} subtitle={<>Request #{shortId(r.id)}</>} />
            <main className="mx-auto max-w-3xl space-y-4 px-4 py-6">
                {error && (
                    <p role="alert" className="notice border-red-200 bg-red-50 text-red-700">
                        Couldn't refresh: {error}
                    </p>
                )}

                <section className="card p-4 sm:p-5" aria-label="Summary">
                    <div className="flex flex-wrap items-center gap-2">
                        <UrgencyBadge level={r.urgency_analysis?.level} />
                        <span className={`chip ${status.chip}`}>{status.label}</span>
                        {r.requested_quantity != null && (
                            <span className="chip bg-gray-100 text-gray-700">
                                {r.fulfilled_quantity} of {r.requested_quantity} sent
                            </span>
                        )}
                        {r.requested_quantity == null && (
                            <span className="chip bg-gray-100 text-gray-700">
                                {r.fulfilled_quantity} sent · quantity unknown
                            </span>
                        )}
                        <RelativeTime
                            iso={r.created_at}
                            className="ml-auto text-xs text-gray-600"
                        />
                    </div>
                    <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-gray-700">
                        <span className="flex items-center gap-1">
                            <MapPin size={14} aria-hidden="true" className="text-gray-500" />
                            {extraction?.location || 'Location not identified'}
                        </span>
                        {extraction?.contact && (
                            <span className="flex items-center gap-1">
                                <Phone size={14} aria-hidden="true" className="text-gray-500" />
                                {extraction.contact}
                            </span>
                        )}
                    </div>
                    <p className="mt-3 text-sm text-gray-600 break-words">“{r.raw_text}”</p>
                    {r.status_reason && (
                        <p className="mt-3 text-sm text-gray-800">
                            <strong>{status.label}:</strong> {r.status_reason}
                        </p>
                    )}
                    {r.duplicate_of && (
                        <p className="mt-3 text-sm text-gray-800">
                            Duplicate of{' '}
                            <Link
                                to={`/requests/${r.duplicate_of}`}
                                className="text-blue-700 underline"
                            >
                                request #{shortId(r.duplicate_of)}
                            </Link>
                        </p>
                    )}
                </section>

                <Section title="Actions">
                    <RequestActions request={r} onChanged={load} />
                </Section>

                <Section title="Why this urgency">
                    <ReasoningPanel urgencyAnalysis={r.urgency_analysis} />
                </Section>

                <Section title="Dispatches">
                    {dispatches.length === 0 ? (
                        <p className="text-sm text-gray-600">Nothing sent yet.</p>
                    ) : (
                        <ul className="divide-y divide-gray-100">
                            {dispatches.map((d) => (
                                <li
                                    key={d.dispatch_id}
                                    className="flex flex-wrap items-baseline justify-between gap-2 py-2 text-sm"
                                >
                                    <span>
                                        <strong>
                                            {d.quantity_dispatched} unit
                                            {d.quantity_dispatched === 1 ? '' : 's'}
                                        </strong>{' '}
                                        from {d.resource_provider}
                                    </span>
                                    <RelativeTime
                                        iso={d.dispatched_at}
                                        className="text-xs text-gray-600"
                                    />
                                </li>
                            ))}
                        </ul>
                    )}
                </Section>

                <Section title="Timeline">
                    {timeline.length === 0 ? (
                        <p className="text-sm text-gray-600">
                            No changes yet: reported and waiting.
                        </p>
                    ) : (
                        <ol className="space-y-2">
                            {timeline.map((entry) => (
                                <li
                                    key={entry.id}
                                    className="flex flex-wrap items-baseline justify-between gap-2 border-l-2 border-gray-300 pl-3 text-sm"
                                >
                                    <span className="break-words">
                                        {entry.text}
                                        {entry.linkTo && (
                                            <>
                                                {' '}
                                                <Link
                                                    to={`/requests/${entry.linkTo}`}
                                                    className="text-blue-700 underline"
                                                >
                                                    (#{shortId(entry.linkTo)})
                                                </Link>
                                            </>
                                        )}
                                    </span>
                                    <RelativeTime
                                        iso={entry.at}
                                        className="text-xs text-gray-600"
                                    />
                                </li>
                            ))}
                        </ol>
                    )}
                </Section>
            </main>
        </>
    );
}
