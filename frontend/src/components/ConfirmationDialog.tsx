import { useState, type ReactNode } from 'react';
import { AlertTriangle, Check, Gauge, Hash, Loader2, MapPin, Package, XCircle } from 'lucide-react';
import type { PreviewResponse, ResourceType } from '../api/client';
import { resourceTypeValues } from '../api/schema';
import Dialog from './Dialog';
import UrgencyBadge from './UrgencyBadge';

export type Corrections = { need_type?: ResourceType; location?: string };

// What a flag from the preview means for the reporter, in words; unknown flags aren't shown.
// missing_contact_info isn't the reporter's problem on the web form, which has no contact field.
const FLAG_NOTES: Record<string, string> = {
    not_a_request:
        "This doesn't read like a request for help. If it is one, send it anyway: a dispatcher will see this note.",
    missing_location:
        'No place was found. Add one under "Fix the need or the place", so a dispatcher knows where to send help.',
    ambiguous_location:
        'The place matched more than one spot. Check it, and correct it if it is wrong.',
};

/**
 * The review before anything is stored: what was understood, and the reporter's answer. "Yes,
 * send it" sends it as it is; "Fix the need or the place" sends it with corrections (the only
 * two fields a reporter can correct, ADR 0017). A failed send keeps the dialog, the preview and
 * the corrections, and says what went wrong; sending again reuses the same message id
 * (CreateRequestForm).
 */
export default function ConfirmationDialog({
    requestData,
    onConfirm,
    onCorrect,
    onClose,
    error,
}: {
    requestData: PreviewResponse | null;
    onConfirm: () => Promise<void>;
    onCorrect: (corrections: Corrections) => Promise<void>;
    /** Back to the message, nothing sent. */
    onClose: () => void;
    /** Why the last send failed, if it did */
    error?: string | null;
}) {
    const [showCorrection, setShowCorrection] = useState(false);
    const [corrections, setCorrections] = useState<Corrections>({});
    const [isSubmitting, setIsSubmitting] = useState(false);

    if (!requestData || !requestData.extraction) return null;
    const { extraction, urgency_analysis } = requestData;

    const run = async (send: () => Promise<void>) => {
        setIsSubmitting(true);
        try {
            await send();
        } finally {
            setIsSubmitting(false);
        }
    };

    const flags = new Set([...(requestData.flags ?? []), ...(extraction.flags ?? [])]);
    if (!extraction.location) flags.add('missing_location');
    const notes = [...flags].filter((f) => f in FLAG_NOTES).map((f) => FLAG_NOTES[f]);

    const unknown = (text: string) => <span className="font-normal text-muted">{text}</span>;
    const row = (Icon: typeof MapPin, name: string, value: ReactNode) => (
        <div>
            <dt className="flex items-center gap-1.5 text-xs text-muted">
                <Icon size={14} aria-hidden="true" className="shrink-0" />
                {name}
            </dt>
            <dd className="mt-0.5 break-words text-base font-semibold text-fg">{value}</dd>
        </div>
    );
    const spinner = <Loader2 size={18} className="animate-spin" aria-hidden="true" />;

    return (
        <Dialog title="Is this what you meant?" onClose={onClose} busy={isSubmitting}>
            <p className="text-sm text-muted">
                Nothing is sent until you answer. Check what was understood:
            </p>

            <dl className="my-4 space-y-3 rounded-lg border border-line bg-surface p-4">
                {row(
                    Package,
                    'Need',
                    extraction.need_type ? (
                        <span className="capitalize">{extraction.need_type}</span>
                    ) : (
                        unknown('Not identified')
                    ),
                )}
                {row(
                    Hash,
                    'Quantity',
                    extraction.quantity != null ? (
                        <span className="tabular-nums">{extraction.quantity}</span>
                    ) : (
                        unknown('Not given')
                    ),
                )}
                {row(MapPin, 'Place', extraction.location || unknown('Not found'))}
                {row(Gauge, 'Urgency', <UrgencyBadge level={urgency_analysis?.level} />)}
            </dl>

            {notes.length > 0 && (
                <ul className="mb-4 space-y-2">
                    {notes.map((note) => (
                        <li key={note} className="notice notice-warning">
                            <AlertTriangle
                                size={16}
                                aria-hidden="true"
                                className="mt-0.5 shrink-0 text-warning"
                            />
                            {note}
                        </li>
                    ))}
                </ul>
            )}

            {error && (
                <div role="alert" className="notice notice-danger mb-4">
                    <XCircle size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-danger" />
                    <span>
                        <strong>Not sent.</strong> {error} Your answers are kept: try again.
                    </span>
                </div>
            )}

            {!showCorrection ? (
                <div className="flex flex-col gap-2 sm:flex-row-reverse">
                    <button
                        onClick={() => run(onConfirm)}
                        disabled={isSubmitting}
                        className="btn-primary sm:flex-1"
                        autoFocus
                    >
                        {isSubmitting ? spinner : <Check size={18} aria-hidden="true" />}
                        {isSubmitting ? 'Sending…' : 'Yes, send it'}
                    </button>
                    <button
                        onClick={() => setShowCorrection(true)}
                        disabled={isSubmitting}
                        className="btn-secondary sm:flex-1"
                    >
                        Fix the need or the place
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
                            value={corrections.need_type ?? ''}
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
                            value={corrections.location ?? ''}
                            onChange={(e) =>
                                setCorrections({ ...corrections, location: e.target.value })
                            }
                        />
                    </div>
                    <div className="flex flex-col gap-2 sm:flex-row-reverse">
                        <button
                            onClick={() => run(() => onCorrect(corrections))}
                            disabled={isSubmitting}
                            className="btn-primary sm:flex-1"
                        >
                            {isSubmitting && spinner}
                            {isSubmitting ? 'Sending…' : 'Send with my corrections'}
                        </button>
                        <button
                            onClick={() => setShowCorrection(false)}
                            disabled={isSubmitting}
                            className="btn-ghost sm:flex-1"
                        >
                            Back
                        </button>
                    </div>
                </div>
            )}
        </Dialog>
    );
}
