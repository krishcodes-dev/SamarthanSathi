import { useState, type FormEvent } from 'react';
import api, { type CrisisRequest, type QueueItem } from '../api/client';
import Modal from './Modal';
import { availableActions, duplicateCandidates } from '../utils/lifecycle';
import { checkReason, checkUnits, MAX_REASON_CHARS } from '../utils/forms';
import { timeAgo } from '../utils/time';

type Panel = 'quantity' | 'cancel' | 'duplicate' | null;

function describe(r: QueueItem): string {
    const need = r.need_type ? r.need_type[0].toUpperCase() + r.need_type.slice(1) : 'Unknown need';
    const place = r.extraction?.location || 'place not identified';
    return `${need} · ${place} · ${timeAgo(r.created_at)}`;
}

/** The dispatcher's actions on one request: only those its state allows. */
export default function RequestActions({
    request,
    onChanged,
}: {
    request: CrisisRequest;
    onChanged: () => void;
}) {
    const actions = availableActions(request);
    const [panel, setPanel] = useState<Panel>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [units, setUnits] = useState('');
    const [reason, setReason] = useState('');
    const [queue, setQueue] = useState<QueueItem[] | null>(null);
    const [original, setOriginal] = useState('');

    const open = (next: Panel) => {
        setPanel(next);
        setError(null);
        setReason('');
        setUnits(String(request.requested_quantity ?? ''));
        setOriginal('');
        if (next === 'duplicate') {
            setQueue(null);
            api.getQueue(200)
                .then(setQueue)
                .catch((e: Error) => setError(`Couldn't load the open requests: ${e.message}`));
        }
    };
    const close = () => !busy && setPanel(null);

    // Run an action; on success close the panel and let the page reload the request.
    const run = async (what: string, call: () => Promise<unknown>) => {
        setBusy(true);
        setError(null);
        try {
            await call();
            setPanel(null);
            onChanged();
        } catch (e) {
            setError(`Couldn't ${what}: ${(e as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    const submitQuantity = (e: FormEvent) => {
        e.preventDefault();
        const problem =
            checkUnits(units, 1) ??
            (reason.trim().length > MAX_REASON_CHARS ? checkReason(reason) : null);
        if (problem) return setError(problem);
        run('correct the quantity', () =>
            api.correctQuantity(request.id, Number(units), reason.trim() || undefined),
        );
    };

    const submitCancel = (e: FormEvent) => {
        e.preventDefault();
        const problem = checkReason(reason);
        if (problem) return setError(problem);
        run('cancel the request', () =>
            api.changeStatus(request.id, { status: 'cancelled', reason: reason.trim() }),
        );
    };

    const submitDuplicate = (e: FormEvent) => {
        e.preventDefault();
        if (!original) return setError('Pick the request this one repeats.');
        run('mark it as a duplicate', () =>
            api.changeStatus(request.id, { status: 'duplicate', duplicate_of: original }),
        );
    };

    if (actions.length === 0) {
        return (
            <p className="text-sm text-gray-600">This request is finished: nothing more to do.</p>
        );
    }

    const candidates = queue ? duplicateCandidates(queue, request.id) : [];
    const alert = error && (
        <p role="alert" className="notice mt-3 border-red-200 bg-red-50 text-red-700">
            {error}
        </p>
    );

    return (
        <div>
            <div className="flex flex-wrap gap-2">
                {actions.includes('close') && (
                    <button
                        className="btn-primary"
                        disabled={busy}
                        onClick={() =>
                            run('close the request', () =>
                                api.changeStatus(request.id, { status: 'closed' }),
                            )
                        }
                    >
                        Close request
                    </button>
                )}
                {actions.includes('mark_fulfilled') && (
                    <button
                        className="btn-primary"
                        disabled={busy}
                        onClick={() =>
                            run('mark it fulfilled', () =>
                                api.changeStatus(request.id, { status: 'fulfilled' }),
                            )
                        }
                    >
                        Mark fulfilled
                    </button>
                )}
                {actions.includes('correct_quantity') && (
                    <button
                        className="btn-secondary"
                        aria-expanded={panel === 'quantity'}
                        onClick={() => (panel === 'quantity' ? close() : open('quantity'))}
                    >
                        Correct quantity
                    </button>
                )}
                {actions.includes('duplicate') && (
                    <button className="btn-secondary" onClick={() => open('duplicate')}>
                        Mark as duplicate
                    </button>
                )}
                {actions.includes('cancel') && (
                    <button className="btn-secondary text-red-700" onClick={() => open('cancel')}>
                        Cancel request
                    </button>
                )}
            </div>

            {panel === null && alert}

            {panel === 'quantity' && (
                <form
                    noValidate
                    onSubmit={submitQuantity}
                    className="mt-4 space-y-3 rounded-lg bg-gray-50 p-4"
                >
                    <div>
                        <label htmlFor="units-needed" className="label">
                            Units needed
                        </label>
                        <input
                            id="units-needed"
                            type="number"
                            inputMode="numeric"
                            min={1}
                            className="field min-h-11 w-32"
                            value={units}
                            onChange={(e) => setUnits(e.target.value)}
                            autoFocus
                        />
                        {request.status === 'in_progress' && (
                            <p className="mt-1 text-xs text-gray-600">
                                {request.fulfilled_quantity} already sent. At or below that, the
                                request becomes fulfilled.
                            </p>
                        )}
                    </div>
                    <div>
                        <label htmlFor="quantity-reason" className="label">
                            Reason (optional)
                        </label>
                        <input
                            id="quantity-reason"
                            className="field min-h-11"
                            value={reason}
                            maxLength={MAX_REASON_CHARS}
                            placeholder="E.g., caller rang back: 6 people"
                            onChange={(e) => setReason(e.target.value)}
                        />
                    </div>
                    {alert}
                    <div className="flex gap-2">
                        <button type="submit" className="btn-primary" disabled={busy}>
                            Save quantity
                        </button>
                        <button type="button" className="btn-ghost" onClick={close}>
                            Cancel
                        </button>
                    </div>
                </form>
            )}

            {panel === 'cancel' && (
                <Modal title="Cancel this request?" onClose={close}>
                    <form noValidate onSubmit={submitCancel} className="space-y-3">
                        <p className="text-sm text-gray-700">
                            A cancelled request leaves the queue for good and takes no more
                            dispatches.
                        </p>
                        <div>
                            <label htmlFor="cancel-reason" className="label">
                                Reason (required)
                            </label>
                            <textarea
                                id="cancel-reason"
                                className="field"
                                rows={3}
                                maxLength={MAX_REASON_CHARS}
                                value={reason}
                                onChange={(e) => setReason(e.target.value)}
                                autoFocus
                            />
                        </div>
                        {alert}
                        <div className="flex flex-wrap justify-end gap-2">
                            <button type="button" className="btn-ghost" onClick={close}>
                                Keep it open
                            </button>
                            <button
                                type="submit"
                                className="btn bg-red-700 text-white hover:bg-red-800"
                                disabled={busy}
                            >
                                Cancel request
                            </button>
                        </div>
                    </form>
                </Modal>
            )}

            {panel === 'duplicate' && (
                <Modal title="Mark as a duplicate?" onClose={close}>
                    <form noValidate onSubmit={submitDuplicate} className="space-y-3">
                        <p className="text-sm text-gray-700">
                            Pick the open request this one repeats. This one then leaves the queue
                            for good.
                        </p>
                        {queue === null && !error && (
                            <p className="text-sm text-gray-600">Loading the open requests…</p>
                        )}
                        {queue && candidates.length === 0 && (
                            <p className="text-sm text-gray-600">
                                There is no other open request to point at.
                            </p>
                        )}
                        {candidates.length > 0 && (
                            <fieldset>
                                <legend className="label">The original request</legend>
                                <div className="max-h-64 space-y-1 overflow-y-auto">
                                    {candidates.map((r) => (
                                        <label
                                            key={r.id}
                                            className="flex min-h-11 cursor-pointer items-start gap-2 rounded-lg border border-gray-200 p-2 text-sm hover:bg-gray-50"
                                        >
                                            <input
                                                type="radio"
                                                name="original"
                                                value={r.id}
                                                checked={original === r.id}
                                                onChange={() => setOriginal(r.id)}
                                                className="mt-1"
                                            />
                                            <span>
                                                <span className="font-medium">{describe(r)}</span>
                                                <span className="block text-gray-600 break-words">
                                                    “{r.raw_text}”
                                                </span>
                                            </span>
                                        </label>
                                    ))}
                                </div>
                            </fieldset>
                        )}
                        {alert}
                        <div className="flex flex-wrap justify-end gap-2">
                            <button type="button" className="btn-ghost" onClick={close}>
                                Keep it open
                            </button>
                            <button
                                type="submit"
                                className="btn-primary"
                                disabled={busy || candidates.length === 0}
                            >
                                Mark as duplicate
                            </button>
                        </div>
                    </form>
                </Modal>
            )}
        </div>
    );
}
