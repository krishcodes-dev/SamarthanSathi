import { useEffect, useRef, useState, type FormEvent } from 'react';
import api, {
    type CrisisRequest,
    type PreviewResponse,
    type SubmitCorrections,
} from '../api/client';
import ConfirmationDialog, { type Corrections } from './ConfirmationDialog';
import ReportConfirmation from './ReportConfirmation';
import { XCircle, Send, Loader2 } from 'lucide-react';

// Only the fields the reporter filled in; nothing filled in means there's nothing to correct.
function toSubmitCorrections({ need_type, location }: Corrections): SubmitCorrections | undefined {
    const place = location?.trim();
    if (!need_type && !place) return undefined;
    return { ...(need_type && { need_type }), ...(place && { location: place }) };
}

// A warm server analyses a message in about a second; past this, the free server is likely waking.
export const SLOW_SUBMIT_MS = 5_000;

export default function CreateRequestForm({
    onSuccess,
}: {
    onSuccess?: (request: CrisisRequest) => void;
}) {
    const [message, setMessage] = useState('');
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [previewData, setPreviewData] = useState<PreviewResponse | null>(null); // Stores preview response
    const [error, setError] = useState<string | null>(null);
    // Why the last send failed: shown in the review dialog, which stays open with its answers.
    const [sendError, setSendError] = useState<string | null>(null);
    const [sent, setSent] = useState<CrisisRequest | null>(null);
    const [slow, setSlow] = useState(false);
    // The id of what is being sent (ADR 0030). The same text and corrections again, a retry after a
    // timeout, reuse it, so the server returns the request it already made instead of a second
    // one. A change to either gets a new id: it is a different message.
    const messageId = useRef<{ key: string; id: string } | null>(null);
    const idFor = (text: string, corrections?: SubmitCorrections) => {
        const key = JSON.stringify([text, corrections ?? null]);
        if (messageId.current?.key !== key) messageId.current = { key, id: crypto.randomUUID() };
        return messageId.current.id;
    };

    useEffect(() => {
        if (!isSubmitting) return setSlow(false);
        const timer = setTimeout(() => setSlow(true), SLOW_SUBMIT_MS);
        return () => clearTimeout(timer);
    }, [isSubmitting]);

    const handleSubmit = async (e: FormEvent) => {
        e.preventDefault();
        setIsSubmitting(true);
        setError(null);
        setSendError(null);
        setPreviewData(null);

        try {
            // STEP 1: Get Preview (No persistence)
            const data = await api.previewRequest(message);
            setPreviewData(data);
            // Dialog will now appear due to previewData presence
        } catch (err) {
            setError((err as Error).message || 'Failed to process request');
            // If preview fails, we just show error, no dialog
        } finally {
            setIsSubmitting(false);
        }
    };

    // STEP 2: store it, with the reporter's corrections if any (ADR 0017). A preview confirmed as
    // correct is also recorded as feedback. A failure keeps the preview and the corrections (the
    // dialog stays open), so sending again is one click, with the same message id.
    const send = async (confirmed: boolean, corrections?: SubmitCorrections) => {
        setSendError(null);
        try {
            const request = await api.submitRequest(
                message,
                corrections,
                idFor(message, corrections),
            );
            if (confirmed) {
                await api.submitUserFeedback({ request_id: request.id, is_correct: true });
            }
            messageId.current = null; // stored: the next report is a new message
            setMessage('');
            setPreviewData(null);
            setSent(request);
            onSuccess?.(request);
        } catch (err) {
            setSendError((err as Error).message);
        }
    };

    if (sent) {
        return <ReportConfirmation code={sent.reference_code} onAnother={() => setSent(null)} />;
    }

    return (
        <div>
            {/* Confirmation Dialog (Preview Gate) */}
            {previewData && (
                <ConfirmationDialog
                    requestData={previewData}
                    onConfirm={() => send(true)}
                    onCorrect={(corrections) => send(false, toSubmitCorrections(corrections))}
                    onClose={() => {
                        setPreviewData(null);
                        setSendError(null);
                    }}
                    error={sendError}
                />
            )}

            {error && (
                <div role="alert" className="notice mb-4 notice-danger text-danger">
                    <XCircle size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                    <span>
                        <strong>Couldn't review it.</strong> {error}
                    </span>
                </div>
            )}

            <form onSubmit={handleSubmit}>
                <label htmlFor="report-message" className="label">
                    What is happening, and where?
                </label>
                <textarea
                    id="report-message"
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    placeholder="Describe the crisis: what is needed, how many, and the nearest landmark (e.g. 'Need 2 ambulances at Andheri Station')"
                    aria-describedby="report-message-hint"
                    className="field h-32 resize-none"
                    disabled={isSubmitting}
                />
                <div
                    id="report-message-hint"
                    className="mt-1 flex justify-between text-xs text-muted"
                >
                    <span className={message.length > 500 ? 'text-danger' : undefined}>
                        {message.length} characters
                    </span>
                    <span>At least 10</span>
                </div>

                {slow && (
                    <p role="status" className="mt-3 text-sm text-muted">
                        Still working: this can take up to a minute after the server has been idle.
                    </p>
                )}

                <div className="mt-4 flex justify-end">
                    <button
                        type="submit"
                        disabled={isSubmitting || !message.trim()}
                        className="btn-primary w-full sm:w-auto"
                    >
                        {isSubmitting ? (
                            <>
                                <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                                Analyzing...
                            </>
                        ) : (
                            <>
                                <Send size={16} aria-hidden="true" /> Review report
                            </>
                        )}
                    </button>
                </div>
            </form>
        </div>
    );
}
