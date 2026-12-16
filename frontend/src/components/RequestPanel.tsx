import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, MapPin, Phone } from 'lucide-react';
import api, {
    type AuditEvent,
    type CrisisRequest,
    type DispatchLogItem,
    type DispatchResult,
    type OutboundMessage,
} from '../api/client';
import useStore from '../store/useStore';
import { describeEvents } from '../utils/events';
import { isOpen } from '../utils/lifecycle';
import { stripEmoji, sentence } from '../utils/reasons';
import { statusStyle } from '../utils/status';
import ChannelBadge from './ChannelBadge';
import DispatchFeedback from './DispatchFeedback';
import EntityPanel from './EntityPanel';
import LoadingSpinner from './LoadingSpinner';
import MatchesMap, { SentFromMap } from './MatchesMap';
import ReasoningPanel from './ReasoningPanel';
import RelativeTime from './RelativeTime';
import ReporterMessages from './ReporterMessages';
import RequestActions from './RequestActions';
import ResourceMatchCard from './ResourceMatchCard';
import Section from './Section';
import Timeline from './Timeline';
import UrgencyBadge from './UrgencyBadge';

type Loaded = {
    request: CrisisRequest;
    dispatches: DispatchLogItem[];
    events: AuditEvent[];
    messages: OutboundMessage[];
};

// Set by the backend on a message that asks for nothing (app/services/intent.py).
const NOT_A_REQUEST_FLAG = 'not_a_request';

const shortId = (id: string) => id.slice(0, 8);
const percent = (value?: number | null) => (value != null ? `${Math.round(value * 100)} %` : '—');

async function fetchRequest(id: string): Promise<Loaded> {
    const [request, dispatches, events, messages] = await Promise.all([
        api.getRequest(id),
        api.getDispatches(id),
        api.getEvents(id),
        api.getMessages(id),
    ]);
    return { request, dispatches, events, messages };
}

/**
 * One request, in full: the workspace's detail pane and the request page (below 768 px) both
 * show this. It loads by id, so it stays when the request leaves the queue, and it reloads
 * whenever `refresh` changes (the parent's live events, a reopened stream, a return to the tab),
 * so a page has one live stream, not two. The feedback form after a dispatch stays open, with what
 * was typed (the store's held and drafts), until it is sent or dismissed.
 */
export default function RequestPanel({
    id,
    refresh = 0,
    nested = false,
    onLoaded,
    onChanged,
}: {
    id: string;
    /** Bump it to reload the request (and its matches) */
    refresh?: number;
    /** Under the workspace's h2: its sections use h3 */
    nested?: boolean;
    onLoaded?: (request: CrisisRequest) => void;
    /** Something changed here (a dispatch, an action): the parent refreshes its own lists */
    onChanged?: () => void;
}) {
    const [data, setData] = useState<Loaded | null>(null);
    const [error, setError] = useState<string | null>(null);
    // The dispatch from here that met the need, until the reload says so too.
    const [justMet, setJustMet] = useState(false);
    // The dispatch that met the need moves focus to the notice (it stays a polite status too)
    const notice = useRef<HTMLDivElement>(null);
    useEffect(() => {
        if (justMet) notice.current?.focus();
    }, [justMet]);
    const [closing, setClosing] = useState(false);
    const [closeError, setCloseError] = useState<string | null>(null);
    const { fetchMatches, hold, syncRow, resourceMatches, loading, error: storeError } = useStore();
    const held = useStore((s) => s.held.includes(id));

    const load = useCallback(
        () =>
            fetchRequest(id).then(
                (loaded) => {
                    setData(loaded);
                    setError(null);
                    syncRow(loaded.request); // its queue row, held or not, says the same
                    onLoaded?.(loaded.request);
                },
                (e: Error) => setError(e.message),
            ),
        // onLoaded is the parent's: a change of it alone needn't reload
        // eslint-disable-next-line react-hooks/exhaustive-deps
        [id],
    );
    useEffect(() => {
        load();
    }, [load, refresh]);

    // Following a link to another request: show nothing of the last one while it loads.
    const current = data?.request.id === id ? data : null;
    const r = current?.request;
    const need = r?.extraction?.need_type;
    // Only while the request as loaded is still open or fulfilled: closed (or cancelled, or marked a
    // duplicate) from Actions meanwhile, the loaded status wins over the dispatch's answer.
    const unfinished = !!r && (r.status === 'fulfilled' || isOpen(r.status));
    const met = unfinished && (justMet || (held && r?.status === 'fulfilled'));
    // Only an open request with a known need takes dispatches (6A question 4).
    const matchable = !!r && isOpen(r.status) && !!need && !met;

    // After each load of the request, not on the refresh itself: a live event can arrive before a
    // dispatch's own answer, and the request as last loaded may already be met (the API's 409).
    useEffect(() => {
        if (matchable) fetchMatches(id);
    }, [matchable, id, r, fetchMatches]);

    if (!current || !r) {
        return error ? (
            <div role="alert" className="notice notice-danger flex-wrap items-center">
                <span className="flex-1">
                    <strong>Couldn't load this request.</strong> {error}
                </span>
                <button onClick={load} className="btn-secondary">
                    Try again
                </button>
            </div>
        ) : (
            <LoadingSpinner text="Loading the request… (a sleeping server takes about a minute to wake)" />
        );
    }

    const level = nested ? 3 : 2;
    const status = statusStyle(met ? 'fulfilled' : r.status);
    const extraction = r.extraction;
    const flags = extraction?.flags ?? [];
    const matchData = resourceMatches[id];
    const matches = matchData?.matches ?? [];
    const { dispatches, events, messages } = current;
    const providers = Object.fromEntries(
        dispatches.map((d) => [d.resource_id, d.resource_provider]),
    );

    const changed = () => {
        onChanged?.();
        load();
    };
    const handleDispatch = (result: DispatchResult) => {
        hold(id, true); // the feedback form opens, and stays through every refresh
        if (result.request_status === 'fulfilled') setJustMet(true);
        changed(); // the reload refetches the matches: the stock and the remaining need changed
    };
    const finishFeedback = () => {
        hold(id, false);
        onChanged?.();
    };
    // The need is met: close it from here.
    const handleClose = async () => {
        setClosing(true);
        setCloseError(null);
        try {
            await api.changeStatus(id, { status: 'closed' });
            hold(id, false); // closed: nothing more to say about it
            setJustMet(false);
            changed();
        } catch (e) {
            setCloseError(`Couldn't close it: ${(e as Error).message}`);
        } finally {
            setClosing(false);
        }
    };

    return (
        <div className="space-y-4">
            {error && (
                <p role="alert" className="notice notice-danger">
                    Couldn't refresh: {error}
                </p>
            )}

            <section className="card p-4 sm:p-5" aria-label="Summary">
                <div className="flex flex-wrap items-center gap-2">
                    <UrgencyBadge level={r.urgency_analysis?.level} />
                    <span className={`chip ${status.chip}`}>{status.label}</span>
                    <ChannelBadge channel={r.channel} />
                    {/* One chip for the quantity: what's still needed until something is sent,
                        then how much of it has been */}
                    {r.requested_quantity == null ? (
                        <span className="chip bg-elevated text-muted">
                            {r.fulfilled_quantity} sent · quantity unknown
                        </span>
                    ) : r.fulfilled_quantity > 0 ? (
                        <span className="chip bg-elevated text-fg">
                            {r.fulfilled_quantity} of {r.requested_quantity} sent
                        </span>
                    ) : (
                        <span className="chip bg-elevated text-fg">
                            {r.remaining_quantity ?? r.requested_quantity} still needed
                        </span>
                    )}
                    <RelativeTime iso={r.created_at} className="ml-auto text-xs text-muted" />
                </div>
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
                    <span className="flex items-center gap-1">
                        <MapPin size={14} aria-hidden="true" />
                        {extraction?.location || 'Location not identified'}
                    </span>
                    {extraction?.contact && (
                        <span className="flex items-center gap-1">
                            <Phone size={14} aria-hidden="true" />
                            {extraction.contact}
                        </span>
                    )}
                </div>
                {/* The original message, masked as the API sends it */}
                <p className="mt-3 break-words text-sm text-fg">“{r.raw_text}”</p>
                {flags.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                        {flags.map((flag) =>
                            // Stored but asks for nothing: a plain label, not a warning.
                            flag === NOT_A_REQUEST_FLAG ? (
                                <span key={flag} className="chip bg-elevated text-muted">
                                    Not a request
                                </span>
                            ) : (
                                <span key={flag} className="chip bg-warning/10 text-warning">
                                    <AlertTriangle size={12} aria-hidden="true" />
                                    {sentence(flag)}
                                </span>
                            ),
                        )}
                    </div>
                )}
                {r.status_reason && (
                    <p className="mt-3 text-sm text-fg">
                        <strong>{status.label}:</strong> {r.status_reason}
                    </p>
                )}
                {r.duplicate_of && (
                    <p className="mt-3 text-sm text-fg">
                        Duplicate of{' '}
                        <Link to={`/requests/${r.duplicate_of}`} className="link">
                            request #{shortId(r.duplicate_of)}
                        </Link>
                    </p>
                )}
            </section>

            {met && (
                <div
                    ref={notice}
                    tabIndex={-1}
                    role="status"
                    className="notice notice-success flex-col"
                >
                    <span>
                        Need met: this request is now fulfilled. Close it once it's confirmed.
                    </span>
                    <button onClick={handleClose} disabled={closing} className="btn-primary">
                        Close request
                    </button>
                    {closeError && (
                        <span role="alert" className="text-danger">
                            {closeError}
                        </span>
                    )}
                </div>
            )}

            {held && (
                <DispatchFeedback
                    key={id}
                    requestId={id}
                    onComplete={finishFeedback}
                    level={level}
                />
            )}

            {(matchable || (isOpen(r.status) && !need)) && (
                <Section title="Ranked resources" level={level}>
                    {!need ? (
                        <p className="text-sm text-muted">
                            The need wasn't identified, so nothing can be matched to it.
                        </p>
                    ) : loading.matches[id] && !matchData ? (
                        <LoadingSpinner size="sm" text="Finding resources…" />
                    ) : storeError.matches[id] ? (
                        <div role="alert" className="notice notice-danger flex-wrap items-center">
                            <span className="flex-1">
                                Couldn't load resources: {storeError.matches[id]}
                            </span>
                            <button onClick={() => fetchMatches(id)} className="btn-secondary">
                                Try again
                            </button>
                        </div>
                    ) : matches.length === 0 ? (
                        <p className="text-sm text-muted">No matching resources found nearby.</p>
                    ) : (
                        <>
                            <MatchesMap request={r} matches={matches} />
                            <ol className="mt-3 space-y-3" aria-label="Ranked resources">
                                {matches.map((match, i) => (
                                    <li key={match.resource_id}>
                                        <ResourceMatchCard
                                            match={match}
                                            rank={i + 1}
                                            requestId={id}
                                            remainingQuantity={matchData?.remaining_quantity}
                                            onDispatch={handleDispatch}
                                            onConflict={load} // the need, then (after it) the matches and their stock
                                            requestLabel={`${r.reference_code} (${need})`}
                                        />
                                    </li>
                                ))}
                            </ol>
                        </>
                    )}
                </Section>
            )}

            <Section title="Actions" level={level}>
                <RequestActions request={r} onChanged={changed} />
            </Section>

            <Section title="Why this urgency" level={level}>
                <ReasoningPanel urgencyAnalysis={r.urgency_analysis} scores={false} />
            </Section>

            <Section title="What was understood" level={level}>
                <EntityPanel extraction={extraction} />
            </Section>

            <Section title="Dispatches" level={level}>
                {/* No longer taking dispatches: where its units came from, on a map */}
                {!matchable && dispatches.length > 0 && (
                    <div className="mb-3">
                        <SentFromMap request={r} dispatches={dispatches} />
                    </div>
                )}
                {dispatches.length === 0 ? (
                    <p className="text-sm text-muted">Nothing sent yet.</p>
                ) : (
                    <ul className="divide-y divide-line">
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
                                    from{' '}
                                    <Link to={`/resources/${d.resource_id}`} className="link">
                                        {d.resource_provider}
                                    </Link>
                                </span>
                                <RelativeTime
                                    iso={d.dispatched_at}
                                    className="text-xs text-muted"
                                />
                            </li>
                        ))}
                    </ul>
                )}
            </Section>

            <Section title="Messages to the reporter" level={level}>
                <ReporterMessages messages={messages} />
            </Section>

            <Section title="Timeline" level={level}>
                <Timeline
                    entries={describeEvents(events, providers)}
                    empty="No changes yet: reported and waiting."
                />
            </Section>

            {/* The secondary numbers, behind one disclosure */}
            <details className="card p-4 text-sm sm:p-5">
                <summary className="min-h-11 cursor-pointer py-2.5 font-semibold text-fg">
                    How it was scored
                </summary>
                <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
                    {(
                        [
                            ['Urgency score', `${r.urgency_analysis?.score ?? '—'} / 100`],
                            ['Urgency confidence', percent(r.urgency_analysis?.confidence)],
                            ['Need confidence', percent(extraction?.need_type_confidence)],
                            ['Place confidence', percent(extraction?.location_confidence)],
                        ] as const
                    ).map(([name, value]) => (
                        <div key={name}>
                            <dt className="text-xs text-muted">{name}</dt>
                            <dd className="tabular-nums text-fg">{value}</dd>
                        </div>
                    ))}
                </dl>
                {matches.length > 0 && (
                    <>
                        <p className="mt-4 text-muted">
                            A ranking score orders these matches against each other, from distance
                            and stock with the weights shown. It is not a probability.
                        </p>
                        <ol className="mt-2 space-y-3">
                            {matches.map((m, i) => (
                                <li key={m.resource_id}>
                                    <p className="font-medium text-fg">
                                        {i + 1}. {m.provider_name}: ranking score{' '}
                                        <span className="tabular-nums">
                                            {m.match_score.toFixed(2)}
                                        </span>
                                    </p>
                                    <ul className="mt-1 list-disc space-y-0.5 pl-5 text-muted">
                                        {m.reasoning.map((line) => (
                                            <li key={line}>{stripEmoji(line)}</li>
                                        ))}
                                    </ul>
                                </li>
                            ))}
                        </ol>
                    </>
                )}
            </details>
        </div>
    );
}
