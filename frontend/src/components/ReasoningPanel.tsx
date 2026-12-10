import type { UrgencyAnalysis } from '../api/client';

export default function ReasoningPanel({
    urgencyAnalysis,
}: {
    urgencyAnalysis?: Partial<UrgencyAnalysis> | null;
}) {
    const { score, reasoning, confidence, flags } = urgencyAnalysis ?? {};
    if (score == null && !reasoning?.length) {
        return <p className="text-sm text-gray-600">No urgency analysis for this request.</p>;
    }

    return (
        <div className="rounded-lg bg-gray-50 p-4 text-sm">
            <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-600">
                {score != null && <span>Score {score}/100</span>}
                {confidence != null && <span>{(confidence * 100).toFixed(0)}% confident</span>}
            </div>
            {reasoning && reasoning.length > 0 && (
                <ul className="space-y-1 text-gray-800">
                    {reasoning.map((line, idx) => (
                        <li key={idx} className="border-l-2 border-gray-300 pl-3">
                            {line}
                        </li>
                    ))}
                </ul>
            )}
            {flags && flags.length > 0 && (
                <ul className="mt-3 space-y-1 text-amber-800">
                    {flags.map((flag, idx) => (
                        <li key={idx}>Flag: {flag}</li>
                    ))}
                </ul>
            )}
        </div>
    );
}
