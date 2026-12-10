import { useState } from 'react';
import { Ambulance, Loader2 } from 'lucide-react';
import api from '../api/client';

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
    onSuccess?: () => void;
}) {
    // The request's quantity, or 1 if it has none, but never more than the resource has.
    const [quantity, setQuantity] = useState(Math.min(suggestedQuantity || 1, maxQuantity));
    const [showConfirm, setShowConfirm] = useState(false);
    const [isDispatching, setIsDispatching] = useState(false);
    const [dispatchError, setDispatchError] = useState<string | null>(null);

    const handleDispatch = async () => {
        if (!requestId || !resourceId) {
            setDispatchError('Internal Error: Missing IDs');
            return;
        }

        setIsDispatching(true);
        setDispatchError(null);

        try {
            await api.dispatchResource(requestId, resourceId, quantity);
            setShowConfirm(false);
            if (onSuccess) onSuccess();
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
            <button onClick={() => setShowConfirm(true)} className="btn-secondary w-full">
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
