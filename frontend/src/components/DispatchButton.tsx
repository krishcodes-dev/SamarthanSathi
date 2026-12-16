import { useEffect, useRef, useState } from 'react';
import { Ambulance, Loader2 } from 'lucide-react';
import api, { ApiError, type DispatchResult } from '../api/client';

/**
 * Dispatch from one resource to one request, after a confirmation that names both, the units and
 * the stock that would be left. One submit: the button is disabled while it is pending. Nothing
 * changes on screen until the server answers (no optimistic stock); a 409 (the stock or the need
 * changed meanwhile) calls `onConflict` to refetch both and asks again with the new numbers.
 */
export default function DispatchButton({
    requestId,
    resourceId,
    requestLabel,
    resourceName,
    suggestedQuantity,
    maxQuantity,
    onSuccess,
    onConflict,
}: {
    requestId: string;
    resourceId: string;
    /** How the confirmation names the request, e.g. "K7M2-9QXA (medical)" */
    requestLabel?: string;
    resourceName?: string;
    suggestedQuantity?: number;
    maxQuantity: number;
    onSuccess?: (result: DispatchResult) => void;
    onConflict?: () => void;
}) {
    const [quantity, setQuantity] = useState(1);
    const [showConfirm, setShowConfirm] = useState(false);
    const [isDispatching, setIsDispatching] = useState(false);
    const [dispatchError, setDispatchError] = useState<string | null>(null);
    // A 409 refetched the numbers: the form stays open, clamped to the new stock, to ask again.
    const [conflict, setConflict] = useState(false);

    // The request's remaining need, or 1 if it is unknown, but never more than the resource has.
    // Set each time the form opens: this card stays mounted while a dispatch from another card
    // changes the remaining need.
    const open = () => {
        setQuantity(Math.min(suggestedQuantity || 1, maxQuantity));
        setConflict(false);
        setShowConfirm(true);
    };
    const units = Math.min(quantity, maxQuantity);

    // Focus goes to the sentence when the form opens (not to Units: on a phone a focused number
    // field opens the keyboard over Dispatch; Tab reaches it next), back to Dispatch on Cancel.
    const sentence = useRef<HTMLParagraphElement>(null);
    const opener = useRef<HTMLButtonElement>(null);
    const cancelled = useRef(false);
    useEffect(() => {
        if (showConfirm) sentence.current?.focus();
        else if (cancelled.current) opener.current?.focus();
        cancelled.current = false;
    }, [showConfirm]);
    const cancel = () => {
        cancelled.current = true;
        setShowConfirm(false);
    };

    const handleDispatch = async () => {
        if (!requestId || !resourceId) {
            setDispatchError('Internal Error: Missing IDs');
            return;
        }

        setIsDispatching(true);
        setDispatchError(null);

        try {
            const result = await api.dispatchResource(requestId, resourceId, units);
            setShowConfirm(false);
            if (onSuccess) onSuccess(result);
        } catch (err) {
            setDispatchError((err as Error).message || 'Dispatch failed');
            if (err instanceof ApiError && err.status === 409) {
                setConflict(true);
                onConflict?.();
            }
        } finally {
            setIsDispatching(false);
        }
    };

    if (showConfirm) {
        const left = maxQuantity - units;
        return (
            <div>
                <p ref={sentence} tabIndex={-1} className="mb-3 text-sm text-fg">
                    Send <strong className="tabular-nums">{units}</strong> unit
                    {units === 1 ? '' : 's'} from <strong>{resourceName ?? 'this resource'}</strong>{' '}
                    to request <strong>{requestLabel ?? 'this request'}</strong>.{' '}
                    <span className="tabular-nums">
                        {left} of {maxQuantity} would be left in stock.
                    </span>
                </p>
                <div className="flex flex-wrap items-end gap-2">
                    <div>
                        <label htmlFor={`qty-${resourceId}`} className="label">
                            Units
                        </label>
                        <input
                            id={`qty-${resourceId}`}
                            type="number"
                            min="1"
                            max={maxQuantity}
                            value={units}
                            onChange={(e) => setQuantity(parseInt(e.target.value) || 1)}
                            className="field min-h-11 w-24"
                            disabled={isDispatching}
                        />
                    </div>
                    <button
                        onClick={handleDispatch}
                        disabled={isDispatching || units < 1}
                        className="btn-primary flex-1"
                    >
                        {isDispatching ? (
                            <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                        ) : (
                            <Ambulance size={16} aria-hidden="true" />
                        )}
                        {isDispatching ? 'Dispatching…' : 'Dispatch'}
                    </button>
                    <button onClick={cancel} disabled={isDispatching} className="btn-ghost">
                        Cancel
                    </button>
                </div>
                {dispatchError && (
                    <p role="alert" className="mt-2 text-sm text-danger">
                        {dispatchError}
                        {conflict &&
                            ' The stock or the need changed meanwhile: the numbers above are the new ones. Check them and dispatch again.'}
                    </p>
                )}
            </div>
        );
    }

    return (
        <div>
            <button ref={opener} onClick={open} className="btn-secondary w-full">
                <Ambulance size={16} aria-hidden="true" />
                Dispatch
            </button>
            {dispatchError && (
                <p role="alert" className="mt-2 text-sm text-danger">
                    {dispatchError}
                </p>
            )}
        </div>
    );
}
