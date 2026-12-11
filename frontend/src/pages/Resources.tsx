import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import api, { type Provider, type Resource, type ResourceType } from '../api/client';
import { resourceTypeValues } from '../api/schema';
import ResourceControls, { PlaceFields } from '../components/ResourceControls';
import { AVAILABILITY, capital, checkPlace, type Place } from '../utils/resources';
import ScreenLayout from '../components/ScreenLayout';
import useSession from '../store/useSession';
import { checkUnits } from '../utils/forms';
import throttle from '../utils/throttle';
import useLiveEvents, { LIVE_REFETCH_MS } from '../utils/useLiveEvents';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';

/**
 * Every resource: what's in stock where. Both roles read it; an admin also adds resources and
 * changes stock, places and archiving here (the controls aren't rendered for a dispatcher).
 */
export default function Resources() {
    usePageTitle('Resources');
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    const [type, setType] = useState<ResourceType | ''>('');
    const [showArchived, setShowArchived] = useState(false);
    const [resources, setResources] = useState<Resource[] | null>(null);
    const [providers, setProviders] = useState<Provider[]>([]);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [done, setDone] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [formError, setFormError] = useState<string | null>(null);

    const [creating, setCreating] = useState(false);
    const [draft, setDraft] = useState<Place & { type: ResourceType; units: string }>({
        provider: '',
        location: '',
        lat: '',
        lng: '',
        type: 'medical',
        units: '0',
    });

    const load = useCallback(async () => {
        setLoadError(null);
        try {
            // The providers fill the admin's forms; a dispatcher has none.
            const [list, provs] = await Promise.all([
                api.listResources(type || undefined, showArchived),
                isAdmin ? api.listProviders() : Promise.resolve([]),
            ]);
            setResources(list);
            setProviders(provs);
        } catch (e) {
            setLoadError((e as Error).message);
        }
    }, [type, showArchived, isAdmin]);
    useEffect(() => {
        load();
    }, [load]);
    useRefetchOnReturn(load);

    // Stock moves with every dispatch: refetch on resource events, and when a stream opens
    // (anything sent while none was open was missed), at most once every LIVE_REFETCH_MS.
    const liveRefetch = useMemo(() => throttle(load, LIVE_REFETCH_MS), [load]);
    useEffect(() => liveRefetch.cancel, [liveRefetch]);
    useLiveEvents(
        useCallback(
            (event) => {
                if (event.kind === 'resource_changed') liveRefetch();
            },
            [liveRefetch],
        ),
        liveRefetch,
    );

    const changed = async (message: string) => {
        setDone(message);
        await load();
    };

    const create = async (e: FormEvent) => {
        e.preventDefault();
        const problem = checkPlace(draft) ?? checkUnits(draft.units, 0);
        if (problem) return setFormError(problem);
        setBusy(true);
        setFormError(null);
        setDone(null);
        try {
            const r = await api.createResource({
                provider_id: draft.provider,
                resource_type: draft.type,
                quantity_available: Number(draft.units),
                location_name: draft.location.trim(),
                latitude: Number(draft.lat),
                longitude: Number(draft.lng),
            });
            setCreating(false);
            await changed(`Added ${r.resource_type} at ${r.location_name} (${r.provider_name}).`);
        } catch (err) {
            setFormError(`Couldn't add the resource: ${(err as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    return (
        <ScreenLayout title="Resources">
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
                {isAdmin && (
                    <button
                        className="btn-primary ml-auto"
                        aria-expanded={creating}
                        onClick={() => {
                            setCreating(!creating);
                            setFormError(null);
                        }}
                    >
                        {creating ? 'Close the form' : 'Add a resource'}
                    </button>
                )}
            </div>

            {isAdmin && creating && (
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
                        {formError && (
                            <p
                                role="alert"
                                className="notice border-red-200 bg-red-50 text-red-700 sm:col-span-2"
                            >
                                {formError}
                            </p>
                        )}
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
                        return (
                            <li key={r.id} className="card p-4">
                                <div className="flex flex-wrap items-start justify-between gap-2">
                                    <div className="min-w-0">
                                        <h3 className="break-words text-sm font-semibold">
                                            <Link
                                                to={`/resources/${r.id}`}
                                                className="text-blue-700 underline"
                                            >
                                                {r.provider_name}
                                            </Link>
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
                                {isAdmin && (
                                    <ResourceControls
                                        resource={r}
                                        providers={providers}
                                        onDone={changed}
                                    />
                                )}
                            </li>
                        );
                    })}
                </ul>
            </section>
        </ScreenLayout>
    );
}
