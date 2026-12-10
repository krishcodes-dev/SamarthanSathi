import { useState } from 'react';
import { Ambulance, Loader2 } from 'lucide-react';
import api, { type DispatchResult } from '../api/client';

export default function DispatchButton({
    requestId,
    resourceId,
    suggestedQuantity,
    maxQuantity,
    onSuccess,
}: {
    requestId: string;
    resourceId: string;
    suggestedQuantity?: number;
    maxQuantity: number;
    onSuccess?: (result: DispatchResult) => void;
}) {
    const [quantity, setQuantity] = useState(1);
    const [showConfirm, setShowConfirm] = useState(false);
    const [isDispatching, setIsDispatching] = useState(false);
    const [dispatchError, setDispatchError] = useState<string | null>(null);

    // The request's remaining need, or 1 if it is unknown, but never more than the resource has.
    // Set each time the form opens: this card stays mounted while a dispatch from another card
    // changes the remaining need.
    const open = () => {
        setQuantity(Math.min(suggestedQuantity || 1, maxQuantity));
        setShowConfirm(true);
    };

    const handleDispatch = async () => {
        if (!requestId || !resourceId) {
            setDispatchError('Internal Error: Missing IDs');
            return;
        }

        setIsDispatching(true);
        setDispatchError(null);

        try {
            const result = await api.dispatchResource(requestId, resourceId, quantity);
            setShowConfirm(false);
            if (onSuccess) onSuccess(result);
        } catch (err) {
            setDispatchError((err as Error).message || 'Dispatch failed');
        } finally {
            setIsDispatching(false);
        }
    };

    if (showConfirm) {
        return (
            <div>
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
                            value={quantity}
                            onChange={(e) => setQuantity(parseInt(e.target.value) || 1)}
                            className="field min-h-11 w-24"
                            disabled={isDispatching}
                        />
                    </div>
                    <button
                        onClick={handleDispatch}
                        disabled={isDispatching || quantity > maxQuantity}
                        className="btn-primary flex-1"
                    >
                        {isDispatching ? (
                            <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                        ) : (
                            <Ambulance size={16} aria-hidden="true" />
                        )}
                        {isDispatching ? 'Dispatching...' : 'Dispatch Resource'}
                    </button>
                    <button
                        onClick={() => setShowConfirm(false)}
                        disabled={isDispatching}
                        className="btn-ghost"
                    >
                        Cancel
                    </button>
                </div>
                {dispatchError && (
                    <p role="alert" className="mt-2 text-sm text-red-700">
                        {dispatchError}
                    </p>
                )}
            </div>
        );
    }

    return (
        <div>
            <button onClick={open} className="btn-secondary w-full">
                <Ambulance size={16} aria-hidden="true" />
                Dispatch Resource
            </button>
            {dispatchError && (
                <p role="alert" className="mt-2 text-sm text-red-700">
                    {dispatchError}
                </p>
            )}
        </div>
    );
}
