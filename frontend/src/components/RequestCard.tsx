import ChannelBadge from './ChannelBadge';
import { useEffect, useState } from 'react';
import UrgencyBadge from './UrgencyBadge';
import ConfidenceBadge from './ConfidenceBadge';
import ReasoningPanel from './ReasoningPanel';
import EntityPanel from './EntityPanel';
import ResourceMatchCard from './ResourceMatchCard';
import DispatchFeedback from './DispatchFeedback';
import LoadingSpinner from './LoadingSpinner';
import useStore from '../store/useStore';
import api from '../api/client';
import { Link } from 'react-router-dom';
import { isOpen } from '../utils/lifecycle';
import type { DispatchResult, EntityExtraction, QueueItem, UrgencyAnalysis } from '../api/client';
import { urgencyStyle } from '../utils/urgency';
import { statusStyle } from '../utils/status';
import { timeAgo } from '../utils/time';
import {
    ChevronDown,
    ChevronUp,
    Search,
    MapPin,
    Phone,
    AlertTriangle,
    FileText,
} from 'lucide-react';

// Set by the backend on a message that asks for nothing (app/services/intent.py).
const NOT_A_REQUEST_FLAG = 'not_a_request';

export default function RequestCard({ request }: { request: QueueItem }) {
    const [showReasoning, setShowReasoning] = useState(false);
    const [showMatches, setShowMatches] = useState(false);
    const [showDetails, setShowDetails] = useState(false);
    // Lives here, not in the match card: the refetch after a dispatch can drop that card.
    const [showFeedback, setShowFeedback] = useState(false);
    // The dispatch that met the need. The request then leaves the queue, so the queue is
    // refreshed only once the feedback form is done, or the form would vanish with this card.
    const [fulfilledBy, setFulfilledBy] = useState<DispatchResult | null>(null);
    const [closing, setClosing] = useState(false);
    const [closeError, setCloseError] = useState<string | null>(null);

    const { fetchMatches, fetchQueue, hold, resourceMatches, loading, error } = useStore();
    // While the feedback form is open, a queue refresh must not drop this card.
    useEffect(() => {
        if (!showFeedback) return;
        hold(request.id, true);
        return () => hold(request.id, false);
    }, [showFeedback, request.id, hold]);
    // Done with the form: let the next refresh drop the card, before asking for it.
    const finishFeedback = () => {
        setShowFeedback(false);
        hold(request.id, false);
    };
    const matchData = resourceMatches[request.id];
    const matches = matchData?.matches ?? [];
    const isLoadingMatches = loading.matches[request.id];
    const matchError = error.matches[request.id];

    // Display only: what the extraction and the scorer explained. Filters, the need and the
    // quantities come from the request's own columns.
    const extraction: Partial<EntityExtraction> = request.extraction ?? {};
    const urgency: Partial<UrgencyAnalysis> = request.urgency_analysis ?? {};
    const status = statusStyle(fulfilledBy ? 'fulfilled' : request.status);
    const sent = fulfilledBy?.fulfilled_quantity ?? request.fulfilled_quantity;

    const handleDispatch = (result: DispatchResult) => {
        setShowFeedback(true);
        if (result.request_status === 'fulfilled') {
            setFulfilledBy(result);
            return;
        }
        // Stock and the remaining need changed: refresh both.
        fetchQueue();
        fetchMatches(request.id);
    };

    // The need is met: close it from here, then the queue refresh drops the card.
    const handleClose = async () => {
        setClosing(true);
        setCloseError(null);
        try {
            await api.changeStatus(request.id, { status: 'closed' });
            finishFeedback(); // closed: nothing more to say about it
            fetchQueue();
        } catch (e) {
            setCloseError(`Couldn't close it: ${(e as Error).message}`);
            setClosing(false);
        }
    };
    const detailsLink = (
        <Link to={`/requests/${request.id}`} className="btn-ghost">
            <FileText size={16} aria-hidden="true" /> View details
        </Link>
    );
    // Only an open request takes dispatches (6A question 4).
    const open = !fulfilledBy && isOpen(request.status);

    const handleFindResources = () => {
        if (!showMatches) {
            setShowMatches(true);
            if (!matches.length && !isLoadingMatches) {
                fetchMatches(request.id);
            }
        } else {
            setShowMatches(false);
        }
    };

    const level = urgencyStyle(request.urgency_level);
    const titleId = `request-${request.id}`;
    const need = request.need_type
        ? request.need_type[0].toUpperCase() + request.need_type.slice(1)
        : 'Need not identified';

    return (
        <article aria-labelledby={titleId} className={`card border-l-4 ${level.bar} p-4 sm:p-5`}>
            {/* What matters first: how urgent, what, where, how long it has waited */}
            <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                    <UrgencyBadge level={request.urgency_level} />
                    <span className={`chip ${status.chip}`}>{status.label}</span>
                    {request.requested_quantity != null && (
                        <span className="chip bg-gray-100 text-gray-700">
                            {sent} of {request.requested_quantity} sent
                        </span>
                    )}
                </div>
                <span className="flex items-center gap-2 text-xs text-gray-600">
                    <span className="font-mono font-semibold text-gray-800" title="Reference code">
                        {request.reference_code}
                    </span>
                    <ChannelBadge channel={request.channel} />
                    <time
                        dateTime={request.created_at}
                        title={new Date(request.created_at).toLocaleString()}
                    >
                        {timeAgo(request.created_at)}
                    </time>
                </span>
            </div>

            <h3 id={titleId} className="mt-3 text-base font-semibold text-gray-900">
                {need}
                {request.requested_quantity ? ` · ${request.requested_quantity} needed` : ''}
            </h3>
            <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm text-gray-700">
                <span className="flex items-center gap-1">
                    <MapPin size={14} aria-hidden="true" className="text-gray-500" />
                    {extraction.location || 'Location not identified'}
                </span>
                {extraction.contact && (
                    <span className="flex items-center gap-1">
                        <Phone size={14} aria-hidden="true" className="text-gray-500" />
                        {extraction.contact}
                    </span>
                )}
            </div>

            {/* The original message, and what the extraction is unsure of: secondary */}
            <p className="mt-3 text-sm text-gray-600 break-words">“{request.raw_text}”</p>
            {(extraction.overall_confidence != null ||
                (extraction.flags && extraction.flags.length > 0)) && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                    {extraction.overall_confidence != null && (
                        <ConfidenceBadge confidence={extraction.overall_confidence} />
                    )}
                    {extraction.flags?.map((flag, idx) =>
                        // Stored but asks for nothing (a question, thanks, an offer): a plain
                        // label, not a warning. It scores U5 and sorts last.
                        flag === NOT_A_REQUEST_FLAG ? (
                            <span key={idx} className="chip bg-gray-100 text-gray-700">
                                not a request
                            </span>
                        ) : (
                            <span key={idx} className="chip bg-amber-50 text-amber-800">
                                <AlertTriangle size={12} aria-hidden="true" />{' '}
                                {flag.replace(/_/g, ' ')}
                            </span>
                        ),
                    )}
                </div>
            )}

            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-gray-100 pt-4">
                {open && (
                    <button
                        onClick={handleFindResources}
                        disabled={!request.need_type}
                        aria-expanded={showMatches}
                        className="btn-primary"
                        title={
                            request.need_type
                                ? undefined
                                : 'Cannot find resources: the need type was not identified'
                        }
                    >
                        <Search size={16} aria-hidden="true" />
                        {request.need_type ? 'Find Resources' : 'Unknown Need'}
                    </button>
                )}
                <button
                    onClick={() => setShowReasoning(!showReasoning)}
                    aria-expanded={showReasoning}
                    className="btn-ghost"
                >
                    Why this urgency
                    {showReasoning ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                </button>
                <button
                    onClick={() => setShowDetails(!showDetails)}
                    aria-expanded={showDetails}
                    className="btn-ghost"
                >
                    Details
                    {showDetails ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                </button>
                {detailsLink}
            </div>

            {showReasoning && (
                <div className="mt-4">
                    <ReasoningPanel urgencyAnalysis={urgency} />
                </div>
            )}

            {showDetails && (
                <div className="mt-4">
                    <EntityPanel extraction={extraction} />
                </div>
            )}

            {showMatches && (
                <section className="mt-4 border-t border-gray-100 pt-4">
                    <h4 className="mb-3 text-sm font-semibold text-gray-900">Nearby resources</h4>

                    {fulfilledBy && (
                        <div
                            role="status"
                            className="notice flex-col border-green-200 bg-green-50 text-green-800"
                        >
                            <span>
                                Need met: this request is now fulfilled. Close it once it's
                                confirmed, or look at its details.
                            </span>
                            <span className="flex flex-wrap gap-2">
                                <button
                                    onClick={handleClose}
                                    disabled={closing}
                                    className="btn-primary"
                                >
                                    Close request
                                </button>
                                {detailsLink}
                            </span>
                            {closeError && (
                                <span role="alert" className="text-red-700">
                                    {closeError}
                                </span>
                            )}
                        </div>
                    )}

                    {!fulfilledBy && isLoadingMatches && (
                        <LoadingSpinner size="sm" text="Finding resources…" />
                    )}

                    {!fulfilledBy && matchError && (
                        <div role="alert" className="notice border-red-200 bg-red-50 text-red-700">
                            <span className="flex-1">Couldn't load resources: {matchError}</span>
                            <button
                                onClick={() => fetchMatches(request.id)}
                                className="btn-secondary"
                            >
                                Try again
                            </button>
                        </div>
                    )}

                    {!fulfilledBy && !isLoadingMatches && !matchError && matches.length === 0 && (
                        <p className="rounded-lg bg-gray-50 p-4 text-center text-sm text-gray-600">
                            No matching resources found nearby.
                        </p>
                    )}

                    {!fulfilledBy && matches.length > 0 && (
                        <div className="space-y-3">
                            {matches.map((match) => (
                                <ResourceMatchCard
                                    key={match.resource_id}
                                    match={match}
                                    requestId={request.id}
                                    remainingQuantity={matchData?.remaining_quantity}
                                    onDispatch={handleDispatch}
                                />
                            ))}
                        </div>
                    )}

                    {showFeedback && (
                        <DispatchFeedback
                            requestId={request.id}
                            onComplete={() => {
                                finishFeedback();
                                if (fulfilledBy) fetchQueue();
                            }}
                        />
                    )}
                </section>
            )}
        </article>
    );
}
