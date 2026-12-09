import { useState, type FormEvent } from 'react';
import client from '../api/client';

export default function DispatchFeedback({
    requestId,
    onComplete,
}: {
    requestId: string;
    onComplete?: () => void;
}) {
    const [extractionRating, setExtractionRating] = useState(0);
    const [matchingRating, setMatchingRating] = useState(0);
    const [comments, setComments] = useState('');
    const [submitting, setSubmitting] = useState(false);
    const [submitted, setSubmitted] = useState(false);

    // If user dismisses or skips
    if (submitted) return null;

    const handleSubmit = async (e: FormEvent) => {
        e.preventDefault();
        setSubmitting(true);

        try {
            // Use the strict dispatcher feedback endpoint
            await client.submitDispatcherFeedback({
                request_id: requestId,
                extraction_rating: extractionRating || null,
                matching_rating: matchingRating || null,
                comment: comments,
            });
        } catch (error) {
            // Silent failure - log but don't alert
            console.error('Feedback submission failed:', error);
        } finally {
            setSubmitting(false);
            setSubmitted(true);
            if (onComplete) onComplete();
        }
    };

    const handleSkip = () => {
        setSubmitted(true);
        if (onComplete) onComplete();
    };

    const stars = (name: string, title: string, value: number, set: (n: number) => void) => (
        <fieldset className="mb-3">
            <legend className="label">{name}</legend>
            <div className="flex">
                {[1, 2, 3, 4, 5].map((star) => (
                    <button
                        key={star}
                        type="button"
                        className={`h-11 w-11 rounded-lg text-2xl hover:bg-gray-100 ${star <= value ? 'text-amber-500' : 'text-gray-300'}`}
                        onClick={() => set(star)}
                        title={title}
                        aria-label={`${name}: ${star} of 5`}
                        aria-pressed={star <= value}
                    >
                        ★
                    </button>
                ))}
            </div>
        </fieldset>
    );

    return (
        <section className="mt-4 rounded-lg border border-gray-200 bg-gray-50 p-4">
            <div className="flex items-start justify-between gap-2">
                <h5 className="text-sm font-semibold text-gray-900">How was this match?</h5>
                <button onClick={handleSkip} className="btn-ghost -mr-2 -mt-2" aria-label="Close">
                    ✕
                </button>
            </div>
            <p className="mb-3 text-xs text-gray-600">Optional: it helps judge the rules.</p>

            <form onSubmit={handleSubmit}>
                {stars(
                    'Extraction accuracy',
                    'Rate extraction quality',
                    extractionRating,
                    setExtractionRating,
                )}
                {stars(
                    'Resource matching',
                    'Rate matching quality',
                    matchingRating,
                    setMatchingRating,
                )}

                <label htmlFor={`comment-${requestId}`} className="label">
                    Comment
                </label>
                <textarea
                    id={`comment-${requestId}`}
                    value={comments}
                    onChange={(e) => setComments(e.target.value)}
                    placeholder="Optional comments on the match..."
                    className="field mb-3 resize-none"
                    rows={2}
                />

                <div className="flex justify-end gap-2">
                    <button type="button" onClick={handleSkip} className="btn-ghost">
                        Skip
                    </button>
                    <button
                        type="submit"
                        disabled={(!extractionRating && !matchingRating) || submitting}
                        className="btn-primary"
                    >
                        {submitting ? 'Sending...' : 'Submit Feedback'}
                    </button>
                </div>
            </form>
        </section>
    );
}
