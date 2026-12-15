import { useState, type FormEvent } from 'react';
import api, { type Provider, type Resource } from '../api/client';
import Dialog from './Dialog';
import { checkPlace, type Place } from '../utils/resources';
import { checkReason, checkUnits, MAX_NAME_CHARS, MAX_REASON_CHARS } from '../utils/forms';

export function PlaceFields({
    idPrefix,
    value,
    onChange,
    providers,
}: {
    idPrefix: string;
    value: Place;
    onChange: (p: Place) => void;
    providers: Provider[];
}) {
    const set = (key: keyof Place) => (e: { target: { value: string } }) =>
        onChange({ ...value, [key]: e.target.value });
    return (
        <>
            <div>
                <label htmlFor={`${idPrefix}-provider`} className="label">
                    Provider
                </label>
                <select
                    id={`${idPrefix}-provider`}
                    className="field min-h-11"
                    value={value.provider}
                    onChange={set('provider')}
                >
                    <option value="">Pick a provider</option>
                    {providers.map((p) => (
                        <option key={p.id} value={p.id}>
                            {p.name}
                        </option>
                    ))}
                </select>
            </div>
            <div>
                <label htmlFor={`${idPrefix}-location`} className="label">
                    Place name
                </label>
                <input
                    id={`${idPrefix}-location`}
                    className="field min-h-11"
                    maxLength={MAX_NAME_CHARS}
                    value={value.location}
                    placeholder="E.g., Andheri Fire Station"
                    onChange={set('location')}
                />
            </div>
            <div className="grid grid-cols-2 gap-2">
                <div>
                    <label htmlFor={`${idPrefix}-lat`} className="label">
                        Latitude
                    </label>
                    <input
                        id={`${idPrefix}-lat`}
                        className="field min-h-11"
                        inputMode="decimal"
                        value={value.lat}
                        placeholder="19.0544"
                        onChange={set('lat')}
                    />
                </div>
                <div>
                    <label htmlFor={`${idPrefix}-lng`} className="label">
                        Longitude
                    </label>
                    <input
                        id={`${idPrefix}-lng`}
                        className="field min-h-11"
                        inputMode="decimal"
                        value={value.lng}
                        placeholder="72.8419"
                        onChange={set('lng')}
                    />
                </div>
            </div>
        </>
    );
}

type Panel = 'edit' | 'stock' | 'archive' | null;

/**
 * An admin's changes to one resource: stock, edit, archive and restore. Render it for admins
 * only (the API refuses everyone else). `onDone` gets a message for the page to show after a
 * change succeeds; the page reloads what it shows.
 */
export default function ResourceControls({
    resource: r,
    providers,
    onDone,
}: {
    resource: Resource;
    providers: Provider[];
    onDone: (message: string) => void | Promise<void>;
}) {
    const [panel, setPanel] = useState<Panel>(null);
    const [busy, setBusy] = useState(false);
    const [formError, setFormError] = useState<string | null>(null);
    const [place, setPlace] = useState<Place>({ provider: '', location: '', lat: '', lng: '' });
    const [direction, setDirection] = useState<1 | -1>(1);
    const [amount, setAmount] = useState('');
    const [reason, setReason] = useState('');

    const open = (kind: Panel) => {
        setPanel(panel === kind ? null : kind);
        setFormError(null);
        setPlace({
            provider: r.provider_id,
            location: r.location_name,
            lat: String(r.latitude),
            lng: String(r.longitude),
        });
        setDirection(1);
        setAmount('');
        setReason('');
    };

    // Run a change; on success close the form and tell the page.
    const run = async (
        what: string,
        call: () => Promise<Resource>,
        message: (r: Resource) => string,
    ) => {
        setBusy(true);
        setFormError(null);
        try {
            const result = await call();
            setPanel(null);
            await onDone(message(result));
        } catch (e) {
            setFormError(`Couldn't ${what}: ${(e as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    const edit = (e: FormEvent) => {
        e.preventDefault();
        const problem = checkPlace(place);
        if (problem) return setFormError(problem);
        run(
            'save the changes',
            () =>
                api.updateResource(r.id, {
                    provider_id: place.provider,
                    location_name: place.location.trim(),
                    latitude: Number(place.lat),
                    longitude: Number(place.lng),
                }),
            (saved) => `Saved ${saved.location_name}.`,
        );
    };

    const stock = (e: FormEvent) => {
        e.preventDefault();
        const problem = checkUnits(amount, 1) ?? checkReason(reason);
        if (problem) return setFormError(problem);
        if (direction < 0 && Number(amount) > r.quantity_available) {
            return setFormError(`There are only ${r.quantity_available} units to remove.`);
        }
        run(
            'change the stock',
            () => api.changeStock(r.id, direction * Number(amount), reason.trim()),
            (saved) =>
                `${direction > 0 ? 'Added' : 'Removed'} ${amount} at ${saved.location_name}: ${saved.quantity_available} units now.`,
        );
    };

    const error = formError && (
        <p role="alert" className="notice notice-danger text-danger">
            {formError}
        </p>
    );

    return (
        <>
            <div className="mt-3 flex flex-wrap gap-2">
                <button
                    className="btn-secondary"
                    aria-expanded={panel === 'stock'}
                    onClick={() => open('stock')}
                >
                    Change stock
                </button>
                <button
                    className="btn-ghost"
                    aria-expanded={panel === 'edit'}
                    onClick={() => open('edit')}
                >
                    Edit
                </button>
                {r.availability === 'archived' ? (
                    <button
                        className="btn-ghost"
                        disabled={busy}
                        onClick={() =>
                            run(
                                'restore it',
                                () => api.restoreResource(r.id),
                                (s) => `Restored ${s.location_name}.`,
                            )
                        }
                    >
                        Restore
                    </button>
                ) : (
                    <button className="btn-ghost text-danger" onClick={() => open('archive')}>
                        Archive
                    </button>
                )}
            </div>
            {!panel && error && <div className="mt-3">{error}</div>}

            {panel === 'stock' && (
                <form
                    noValidate
                    onSubmit={stock}
                    className="mt-3 space-y-3 rounded-lg bg-elevated p-4"
                >
                    <fieldset>
                        <legend className="label">Change</legend>
                        <div className="flex gap-2">
                            {([1, -1] as const).map((d) => (
                                <label
                                    key={d}
                                    className={`btn border ${direction === d ? 'border-brand bg-brand text-canvas' : 'border-control bg-transparent text-fg'} cursor-pointer`}
                                >
                                    <input
                                        type="radio"
                                        name={`direction-${r.id}`}
                                        className="sr-only"
                                        checked={direction === d}
                                        onChange={() => setDirection(d)}
                                    />
                                    {d > 0 ? '+ Add' : '− Remove'}
                                </label>
                            ))}
                        </div>
                    </fieldset>
                    <div>
                        <label htmlFor={`amount-${r.id}`} className="label">
                            Units to {direction > 0 ? 'add' : 'remove'}
                        </label>
                        <input
                            id={`amount-${r.id}`}
                            type="number"
                            inputMode="numeric"
                            min={1}
                            className="field min-h-11 w-32"
                            value={amount}
                            onChange={(e) => setAmount(e.target.value)}
                            autoFocus
                        />
                    </div>
                    <div>
                        <label htmlFor={`reason-${r.id}`} className="label">
                            Reason (required)
                        </label>
                        <input
                            id={`reason-${r.id}`}
                            className="field min-h-11"
                            maxLength={MAX_REASON_CHARS}
                            value={reason}
                            placeholder={
                                direction > 0
                                    ? 'E.g., truck arrived from the depot'
                                    : 'E.g., damaged in transit'
                            }
                            onChange={(e) => setReason(e.target.value)}
                        />
                    </div>
                    {error}
                    <div className="flex gap-2">
                        <button type="submit" className="btn-primary" disabled={busy}>
                            {direction > 0 ? 'Add units' : 'Remove units'}
                        </button>
                        <button type="button" className="btn-ghost" onClick={() => setPanel(null)}>
                            Cancel
                        </button>
                    </div>
                </form>
            )}

            {panel === 'edit' && (
                <form
                    noValidate
                    onSubmit={edit}
                    className="mt-3 grid gap-3 rounded-lg bg-elevated p-4 sm:grid-cols-2"
                >
                    <PlaceFields
                        idPrefix={`edit-${r.id}`}
                        value={place}
                        onChange={setPlace}
                        providers={providers}
                    />
                    <p className="text-xs text-muted sm:col-span-2">
                        The type and the stock aren't edited here: stock moves with Change stock,
                        and a different type is a new resource.
                    </p>
                    <div className="sm:col-span-2">{error}</div>
                    <div className="flex gap-2 sm:col-span-2">
                        <button type="submit" className="btn-primary" disabled={busy}>
                            Save changes
                        </button>
                        <button type="button" className="btn-ghost" onClick={() => setPanel(null)}>
                            Cancel
                        </button>
                    </div>
                </form>
            )}

            {panel === 'archive' && (
                <Dialog
                    title="Archive this resource?"
                    onClose={() => !busy && setPanel(null)}
                    busy={busy}
                >
                    <p className="text-sm text-muted">
                        {r.provider_name} at {r.location_name} won't be matched or dispatched until
                        it's restored. Its dispatch history stays.
                    </p>
                    <div className="mt-3">{error}</div>
                    <div className="mt-4 flex flex-wrap justify-end gap-2">
                        <button className="btn-ghost" onClick={() => setPanel(null)}>
                            Keep it
                        </button>
                        <button
                            className="btn-danger"
                            disabled={busy}
                            onClick={() =>
                                run(
                                    'archive it',
                                    () => api.archiveResource(r.id),
                                    (s) => `Archived ${s.location_name}.`,
                                )
                            }
                        >
                            Archive
                        </button>
                    </div>
                </Dialog>
            )}
        </>
    );
}
