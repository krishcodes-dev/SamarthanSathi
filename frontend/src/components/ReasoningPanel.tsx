import { AlertTriangle } from 'lucide-react';
import type { UrgencyAnalysis } from '../api/client';
import { sentence, stripEmoji } from '../utils/reasons';

/** The urgency's reasons as a list (leading emoji dropped), and its flags. `scores` adds the score
 * and the confidence; the request panel shows those under its one "How it was scored" disclosure
 * instead. */
export default function ReasoningPanel({
    urgencyAnalysis,
    scores = true,
}: {
    urgencyAnalysis?: Partial<UrgencyAnalysis> | null;
    scores?: boolean;
}) {
    const { score, reasoning, confidence, flags } = urgencyAnalysis ?? {};
    if (score == null && !reasoning?.length) {
        return <p className="text-sm text-muted">No urgency analysis for this request.</p>;
    }

    return (
        <div className="rounded-lg bg-elevated p-4 text-sm">
            {scores && (
                <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
                    {score != null && <span>Score {score}/100</span>}
                    {confidence != null && <span>{(confidence * 100).toFixed(0)}% confident</span>}
                </div>
            )}
            {reasoning && reasoning.length > 0 && (
                <ul className="space-y-1 text-fg">
                    {reasoning.map((line, idx) => (
                        <li key={idx} className="border-l-2 border-line pl-3">
                            {stripEmoji(line)}
                        </li>
                    ))}
                </ul>
            )}
            {flags && flags.length > 0 && (
                // The same warning chip as the request panel's flags, in sentence case
                <ul className="mt-3 flex flex-wrap gap-2" aria-label="Flags">
                    {flags.map((flag, idx) => (
                        <li key={idx} className="chip bg-warning/10 text-warning">
                            <AlertTriangle size={12} aria-hidden="true" />
                            {sentence(flag)}
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
