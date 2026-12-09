import { useEffect, useState, type FormEvent } from 'react';
import api, { type PreviewResponse, type SubmitCorrections } from '../api/client';
import ConfirmationDialog, { type Corrections } from './ConfirmationDialog';
import { CheckCircle, XCircle, Send, Loader2 } from 'lucide-react';

// Only the fields the reporter filled in; nothing filled in means there's nothing to correct.
function toSubmitCorrections({ need_type, location }: Corrections): SubmitCorrections | undefined {
    const place = location?.trim();
    if (!need_type && !place) return undefined;
    return { ...(need_type && { need_type }), ...(place && { location: place }) };
}

// A warm server analyses a message in about a second; past this, the free server is likely waking.
export const SLOW_SUBMIT_MS = 5_000;

export default function CreateRequestForm({ onSuccess }: { onSuccess?: () => void }) {
    const [message, setMessage] = useState('');
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [previewData, setPreviewData] = useState<PreviewResponse | null>(null); // Stores preview response
    const [error, setError] = useState<string | null>(null);
    const [successMessage, setSuccessMessage] = useState('');
    const [slow, setSlow] = useState(false);

    useEffect(() => {
        if (!isSubmitting) return setSlow(false);
        const timer = setTimeout(() => setSlow(true), SLOW_SUBMIT_MS);
        return () => clearTimeout(timer);
    }, [isSubmitting]);

    const handleSubmit = async (e: FormEvent) => {
        e.preventDefault();
        setIsSubmitting(true);
        setError(null);
        setSuccessMessage('');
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

    // Callback for "Yes, Correct"
    const handleConfirm = async () => {
        try {
            // STEP 2: Submit Real Request
            const request = await api.submitRequest(message);

            // STEP 3: Submit Positive Feedback (Audit)
            await api.submitUserFeedback({
                request_id: request.id,
                is_correct: true,
            });

            // Success State
            setSuccessMessage(`Request #${request.id.slice(0, 8)} submitted successfully.`);
            setMessage('');
            setPreviewData(null);
            if (onSuccess) onSuccess();

            // Auto-hide success message
            setTimeout(() => setSuccessMessage(''), 5000);
        } catch (err) {
            setPreviewData(null);
            setError((err as Error).message);
        }
    };

    // Callback for "No, Incorrect" (with corrections)
    const handleCorrect = async (corrections: Corrections) => {
        try {
            // STEP 2: Submit with the corrections; the backend applies and stores them (ADR 0017)
            await api.submitRequest(message, toSubmitCorrections(corrections));

            // Success State
            setSuccessMessage(`Request submitted with corrections.`);
            setMessage('');
            setPreviewData(null);
            if (onSuccess) onSuccess();

            setTimeout(() => setSuccessMessage(''), 5000);
        } catch (err) {
            setPreviewData(null);
            setError((err as Error).message);
        }
    };

    return (
        <div>
            {/* Confirmation Dialog (Preview Gate) */}
            {previewData && (
                <ConfirmationDialog
                    requestData={previewData}
                    onConfirm={handleConfirm}
                    onCorrect={handleCorrect}
                />
            )}

            {successMessage && !previewData && (
                <p
                    role="status"
                    className="notice mb-4 border-green-200 bg-green-50 font-medium text-green-700"
                >
                    <CheckCircle size={16} aria-hidden="true" className="mt-0.5" /> {successMessage}
                </p>
            )}

            {error && (
                <div role="alert" className="notice mb-4 border-red-200 bg-red-50 text-red-700">
                    <XCircle size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                    <span>
                        <strong>Submission Failed.</strong> {error}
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
                    className="mt-1 flex justify-between text-xs text-gray-600"
                >
                    <span className={message.length > 500 ? 'text-red-700' : undefined}>
                        {message.length} characters
                    </span>
                    <span>At least 10</span>
                </div>

                {slow && (
                    <p role="status" className="mt-3 text-sm text-gray-600">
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
                                <Send size={16} aria-hidden="true" /> Submit Report
                            </>
                        )}
                    </button>
                </div>
            </form>
        </div>
    );
}
