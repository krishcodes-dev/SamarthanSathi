import { useState, type ReactNode } from 'react';
import { levelCode, urgencyStyle } from '../utils/urgency';
import type { PreviewResponse, ResourceType } from '../api/client';
import { resourceTypeValues } from '../api/schema';
import { Package, MapPin, Gauge, Check, X, Loader2 } from 'lucide-react';

export type Corrections = { need_type?: ResourceType; location?: string };

export default function ConfirmationDialog({
    requestData,
    onConfirm,
    onCorrect,
}: {
    requestData: PreviewResponse | null;
    onConfirm: () => Promise<void>;
    onCorrect: (corrections: Corrections) => Promise<void>;
}) {
    const [showCorrection, setShowCorrection] = useState(false);
    const [corrections, setCorrections] = useState<Corrections>({});
    const [isSubmitting, setIsSubmitting] = useState(false);

    // Defensive check
    if (!requestData || !requestData.extraction) return null;

    const { extraction, urgency_analysis } = requestData;
    const urgency = urgencyStyle(urgency_analysis?.level);

    const handleConfirm = async () => {
        setIsSubmitting(true);
        try {
            await onConfirm();
        } finally {
            setIsSubmitting(false);
        }
    };

    const handleCorrect = async () => {
        setIsSubmitting(true);
        try {
            await onCorrect(corrections);
        } finally {
            setIsSubmitting(false);
        }
    };

    const row = (Icon: typeof MapPin, name: string, value: ReactNode) => (
        <div className="flex items-start gap-3">
            <Icon size={18} aria-hidden="true" className="mt-0.5 text-gray-500" />
            <div>
                <div className="text-xs text-gray-600">{name}</div>
                <div className="text-base font-semibold text-gray-900">{value}</div>
            </div>
        </div>
    );

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
            <div
                role="dialog"
                aria-modal="true"
                aria-labelledby="confirm-title"
                className="card max-h-[90vh] w-full max-w-md overflow-y-auto p-6"
            >
                <h2 id="confirm-title" className="text-lg font-semibold text-gray-900">
                    Is this what you meant?
                </h2>
                <p className="mt-1 text-sm text-gray-600">
                    Check what was understood before the report is sent.
                </p>

                <div className="my-5 space-y-3 rounded-lg bg-gray-50 p-4">
                    {row(
                        Package,
                        'Need',
                        <span className="capitalize">{extraction.need_type || 'Unknown'}</span>,
                    )}
                    {row(MapPin, 'Place', extraction.location || 'Unknown')}
                    {row(
                        Gauge,
                        'Urgency',
                        <span className="flex items-center gap-2">
                            <span
                                className={`chip text-sm font-bold ${urgency.bg} ${urgency.text}`}
                            >
                                {levelCode(urgency_analysis?.level) || 'N/A'}
                            </span>
                            <span className="text-sm font-medium text-gray-700">
                                ({urgency.name})
                            </span>
                        </span>,
                    )}
                </div>

                {!showCorrection ? (
                    <div className="flex gap-3">
                        <button
                            onClick={handleConfirm}
                            disabled={isSubmitting}
                            className="btn-primary flex-1"
                            autoFocus
                        >
                            {isSubmitting ? (
                                <Loader2 size={18} className="animate-spin" aria-label="Sending" />
                            ) : (
                                <>
                                    <Check size={18} aria-hidden="true" /> Correct
                                </>
                            )}
                        </button>
                        <button
                            onClick={() => setShowCorrection(true)}
                            disabled={isSubmitting}
                            className="btn-secondary flex-1"
                        >
                            <X size={18} aria-hidden="true" /> Incorrect
                        </button>
                    </div>
                ) : (
                    <div className="space-y-4">
                        <div>
                            <label htmlFor="correct-need" className="label">
                                Correct need
                            </label>
                            <select
                                id="correct-need"
                                className="field min-h-11"
                                onChange={(e) =>
                                    setCorrections({
                                        ...corrections,
                                        // The options below are exactly resourceTypeValues.
                                        need_type: (e.target.value || undefined) as
                                            ResourceType | undefined,
                                    })
                                }
                            >
                                <option value="">Keep as it is</option>
                                {resourceTypeValues.map((type) => (
                                    <option key={type} value={type}>
                                        {type[0].toUpperCase() + type.slice(1)}
                                    </option>
                                ))}
                            </select>
                        </div>
                        <div>
                            <label htmlFor="correct-place" className="label">
                                Correct place
                            </label>
                            <input
                                id="correct-place"
                                type="text"
                                placeholder="E.g., Andheri West"
                                className="field min-h-11"
                                onChange={(e) =>
                                    setCorrections({ ...corrections, location: e.target.value })
                                }
                            />
                        </div>
                        <div className="flex gap-3">
                            <button
                                onClick={() => setShowCorrection(false)}
                                className="btn-ghost flex-1"
                            >
                                Cancel
                            </button>
                            <button
                                onClick={handleCorrect}
                                disabled={isSubmitting}
                                className="btn-primary flex-1"
                            >
                                {isSubmitting ? 'Submitting...' : 'Submit Correction'}
                            </button>
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
}
