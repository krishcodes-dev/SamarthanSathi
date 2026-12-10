import { useCallback, useEffect, useState, type FormEvent } from 'react';
import api, {
    type Availability,
    type Provider,
    type Resource,
    type ResourceType,
} from '../../api/client';
import { resourceTypeValues } from '../../api/schema';
import AdminLayout from './AdminLayout';
import Modal from '../../components/Modal';
import {
    checkCoordinates,
    checkName,
    checkReason,
    checkUnits,
    MAX_NAME_CHARS,
    MAX_REASON_CHARS,
} from '../../utils/forms';
import usePageTitle from '../../utils/usePageTitle';

const AVAILABILITY: Record<Availability, { label: string; chip: string }> = {
    available: { label: 'Available', chip: 'bg-green-50 text-green-800' },
    out_of_stock: { label: 'Out of stock', chip: 'bg-amber-50 text-amber-800' },
    archived: { label: 'Archived', chip: 'bg-gray-100 text-gray-700' },
};

const capital = (s: string) => s[0].toUpperCase() + s.slice(1);

type Panel = { id: string; kind: 'edit' | 'stock' | 'archive' } | null;

/** The fields shared by create and edit: place, coordinates, provider. */
type Place = { provider: string; location: string; lat: string; lng: string };

function checkPlace(p: Place): string | null {
    if (!p.provider) return 'Pick a provider.';
    return checkName(p.location, 'place name') ?? checkCoordinates(p.lat, p.lng);
}

function PlaceFields({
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

export default function AdminResources() {
    usePageTitle('Admin · Resources');
    const [type, setType] = useState<ResourceType | ''>('');
    const [showArchived, setShowArchived] = useState(false);
    const [resources, setResources] = useState<Resource[] | null>(null);
    const [providers, setProviders] = useState<Provider[]>([]);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [done, setDone] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [formError, setFormError] = useState<string | null>(null);

    const [creating, setCreating] = useState(false);
    const blank: Place = { provider: '', location: '', lat: '', lng: '' };
    const [draft, setDraft] = useState<Place & { type: ResourceType; units: string }>({
        ...blank,
        type: 'medical',
        units: '0',
    });

    const [panel, setPanel] = useState<Panel>(null);
    const [place, setPlace] = useState<Place>(blank);
    const [direction, setDirection] = useState<1 | -1>(1);
    const [amount, setAmount] = useState('');
    const [reason, setReason] = useState('');

    const load = useCallback(async () => {
        setLoadError(null);
        try {
            const [list, provs] = await Promise.all([
                api.listResources(type || undefined, showArchived),
                api.listProviders(),
            ]);
            setResources(list);
            setProviders(provs);
        } catch (e) {
            setLoadError((e as Error).message);
        }
    }, [type, showArchived]);
    useEffect(() => {
        load();
    }, [load]);

    // Run a change; on success say so, close the form and reload the list.
    const run = async (
        what: string,
        call: () => Promise<Resource>,
        message: (r: Resource) => string,
    ) => {
        setBusy(true);
        setFormError(null);
        setDone(null);
        try {
            const result = await call();
            setPanel(null);
            setCreating(false);
            setDone(message(result));
            await load();
        } catch (e) {
            setFormError(`Couldn't ${what}: ${(e as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    const openPanel = (r: Resource, kind: 'edit' | 'stock' | 'archive') => {
        setPanel({ id: r.id, kind });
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

    const create = (e: FormEvent) => {
        e.preventDefault();
        const problem = checkPlace(draft) ?? checkUnits(draft.units, 0);
        if (problem) return setFormError(problem);
        run(
            'add the resource',
            () =>
                api.createResource({
                    provider_id: draft.provider,
                    resource_type: draft.type,
                    quantity_available: Number(draft.units),
                    location_name: draft.location.trim(),
                    latitude: Number(draft.lat),
                    longitude: Number(draft.lng),
                }),
            (r) => `Added ${r.resource_type} at ${r.location_name} (${r.provider_name}).`,
        );
    };

    const edit = (e: FormEvent, r: Resource) => {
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

    const stock = (e: FormEvent, r: Resource) => {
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
        <p role="alert" className="notice border-red-200 bg-red-50 text-red-700">
            {formError}
        </p>
    );
    const archiving = panel?.kind === 'archive' ? resources?.find((r) => r.id === panel.id) : null;

    return (
        <AdminLayout title="Resources">
            <div className="flex flex-wrap items-end gap-3">
                <div>
                    <label htmlFor="type-filter" className="label">
                        Type
                    </label>
                    <select
                        id="type-filter"
                        className="field min-h-11"
                        value={type}
                        onChange={(e) => setType(e.target.value as ResourceType | '')}
                    >
                        <option value="">All types</option>
                        {resourceTypeValues.map((t) => (
                            <option key={t} value={t}>
                                {capital(t)}
                            </option>
                        ))}
                    </select>
                </div>
                <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm">
                    <input
                        type="checkbox"
                        checked={showArchived}
                        onChange={(e) => setShowArchived(e.target.checked)}
                        className="h-5 w-5"
                    />
                    Show archived
                </label>
                <button
                    className="btn-primary ml-auto"
                    aria-expanded={creating}
                    onClick={() => {
                        setCreating(!creating);
                        setPanel(null);
                        setFormError(null);
                    }}
                >
                    {creating ? 'Close the form' : 'Add a resource'}
                </button>
            </div>

            {creating && (
                <section className="card p-4 sm:p-5" aria-labelledby="add-resource">
                    <h2 id="add-resource" className="mb-3 text-base font-semibold">
                        Add a resource
                    </h2>
                    <form noValidate onSubmit={create} className="grid gap-3 sm:grid-cols-2">
                        <PlaceFields
                            idPrefix="new"
                            value={draft}
                            onChange={(p) => setDraft({ ...draft, ...p })}
                            providers={providers}
                        />
                        <div>
                            <label htmlFor="new-type" className="label">
                                Type
                            </label>
                            <select
                                id="new-type"
                                className="field min-h-11"
                                value={draft.type}
                                onChange={(e) =>
                                    setDraft({ ...draft, type: e.target.value as ResourceType })
                                }
                            >
                                {resourceTypeValues.map((t) => (
                                    <option key={t} value={t}>
                                        {capital(t)}
                                    </option>
                                ))}
                            </select>
                            <p className="mt-1 text-xs text-gray-600">
                                Fixed once added: for another type, add another resource.
                            </p>
                        </div>
                        <div>
                            <label htmlFor="new-units" className="label">
                                Units in stock
                            </label>
                            <input
                                id="new-units"
                                type="number"
                                inputMode="numeric"
                                min={0}
                                className="field min-h-11"
                                value={draft.units}
                                onChange={(e) => setDraft({ ...draft, units: e.target.value })}
                            />
                        </div>
                        <div className="sm:col-span-2">{error}</div>
                        <div className="flex gap-2 sm:col-span-2">
                            <button type="submit" className="btn-primary" disabled={busy}>
                                Add resource
                            </button>
                            <button
                                type="button"
                                className="btn-ghost"
                                onClick={() => setCreating(false)}
                            >
                                Cancel
                            </button>
                        </div>
                    </form>
                </section>
            )}

            {done && (
                <p role="status" className="notice border-green-200 bg-green-50 text-green-800">
                    {done}
                </p>
            )}

            {!panel && !creating && error}

            <section aria-labelledby="resource-list" className="space-y-3">
                <h2 id="resource-list" className="text-base font-semibold">
                    Resources{resources ? ` (${resources.length})` : ''}
                </h2>
                {loadError && (
                    <div
                        role="alert"
                        className="notice flex-wrap items-center border-red-200 bg-red-50 text-red-700"
                    >
                        <span className="flex-1">Couldn't load the resources: {loadError}</span>
                        <button onClick={load} className="btn-secondary">
                            Try again
                        </button>
                    </div>
                )}
                {!resources && !loadError && (
                    <p className="text-sm text-gray-600">
                        Loading resources… (a sleeping server takes about a minute to wake)
                    </p>
                )}
                {resources?.length === 0 && (
                    <p className="card p-6 text-center text-sm text-gray-600">
                        No resources {type ? `of type ${type} ` : ''}
                        {showArchived ? '' : '(archived ones are hidden)'}.
                    </p>
                )}
                <ul className="space-y-3">
                    {resources?.map((r) => {
                        const availability = AVAILABILITY[r.availability];
                        const open = panel?.id === r.id ? panel.kind : null;
                        return (
                            <li key={r.id} className="card p-4">
                                <div className="flex flex-wrap items-start justify-between gap-2">
                                    <div className="min-w-0">
                                        <h3 className="break-words text-sm font-semibold">
                                            {r.provider_name}
                                        </h3>
                                        <p className="break-words text-sm text-gray-700">
                                            {capital(r.resource_type)} · {r.location_name}
                                        </p>
                                    </div>
                                    <div className="flex items-center gap-2">
                                        <span className="text-sm font-medium">
                                            {r.quantity_available} units
                                        </span>
                                        <span className={`chip ${availability.chip}`}>
                                            {availability.label}
                                        </span>
                                    </div>
                                </div>
                                <div className="mt-3 flex flex-wrap gap-2">
                                    <button
                                        className="btn-secondary"
                                        aria-expanded={open === 'stock'}
                                        onClick={() =>
                                            open === 'stock'
                                                ? setPanel(null)
                                                : openPanel(r, 'stock')
                                        }
                                    >
                                        Change stock
                                    </button>
                                    <button
                                        className="btn-ghost"
                                        aria-expanded={open === 'edit'}
                                        onClick={() =>
                                            open === 'edit' ? setPanel(null) : openPanel(r, 'edit')
                                        }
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
                                        <button
                                            className="btn-ghost text-red-700"
                                            onClick={() => openPanel(r, 'archive')}
                                        >
                                            Archive
                                        </button>
                                    )}
                                </div>
                                {open === 'stock' && (
                                    <form
                                        noValidate
                                        onSubmit={(e) => stock(e, r)}
                                        className="mt-3 space-y-3 rounded-lg bg-gray-50 p-4"
                                    >
                                        <fieldset>
                                            <legend className="label">Change</legend>
                                            <div className="flex gap-2">
                                                {([1, -1] as const).map((d) => (
                                                    <label
                                                        key={d}
                                                        className={`btn border ${direction === d ? 'border-gray-900 bg-gray-900 text-white' : 'border-gray-300 bg-white text-gray-800'} cursor-pointer`}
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
                                            <button
                                                type="submit"
                                                className="btn-primary"
                                                disabled={busy}
                                            >
                                                {direction > 0 ? 'Add units' : 'Remove units'}
                                            </button>
                                            <button
                                                type="button"
                                                className="btn-ghost"
                                                onClick={() => setPanel(null)}
                                            >
                                                Cancel
                                            </button>
                                        </div>
                                    </form>
                                )}

                                {open === 'edit' && (
                                    <form
                                        noValidate
                                        onSubmit={(e) => edit(e, r)}
                                        className="mt-3 grid gap-3 rounded-lg bg-gray-50 p-4 sm:grid-cols-2"
                                    >
                                        <PlaceFields
                                            idPrefix={`edit-${r.id}`}
                                            value={place}
                                            onChange={setPlace}
                                            providers={providers}
                                        />
                                        <p className="text-xs text-gray-600 sm:col-span-2">
                                            The type and the stock aren't edited here: stock moves
                                            with Change stock, and a different type is a new
                                            resource.
                                        </p>
                                        <div className="sm:col-span-2">{error}</div>
                                        <div className="flex gap-2 sm:col-span-2">
                                            <button
                                                type="submit"
                                                className="btn-primary"
                                                disabled={busy}
                                            >
                                                Save changes
                                            </button>
                                            <button
                                                type="button"
                                                className="btn-ghost"
                                                onClick={() => setPanel(null)}
                                            >
                                                Cancel
                                            </button>
                                        </div>
                                    </form>
                                )}
                            </li>
                        );
                    })}
                </ul>
            </section>

            {archiving && (
                <Modal title="Archive this resource?" onClose={() => !busy && setPanel(null)}>
                    <p className="text-sm text-gray-700">
                        {archiving.provider_name} at {archiving.location_name} won't be matched or
                        dispatched until it's restored. Its dispatch history stays.
                    </p>
                    <div className="mt-3">{error}</div>
                    <div className="mt-4 flex flex-wrap justify-end gap-2">
                        <button className="btn-ghost" onClick={() => setPanel(null)}>
                            Keep it
                        </button>
                        <button
                            className="btn bg-red-700 text-white hover:bg-red-800"
                            disabled={busy}
                            onClick={() =>
                                run(
                                    'archive it',
                                    () => api.archiveResource(archiving.id),
                                    (s) => `Archived ${s.location_name}.`,
                                )
                            }
                        >
                            Archive
                        </button>
                    </div>
                </Modal>
            )}
        </AdminLayout>
    );
}
