import { Suspense, useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
    ArrowDown,
    ArrowUp,
    ChevronsUpDown,
    List,
    Map as MapIcon,
    Plus,
    Search,
} from 'lucide-react';
import api, { type Provider, type Resource, type ResourceType } from '../api/client';
import { resourceTypeValues } from '../api/schema';
import AppShell from '../components/AppShell';
import Dialog from '../components/Dialog';
import { FieldError, FormActions } from '../components/FormParts';
import ResourceControls, { PlaceFields } from '../components/ResourceControls';
import useSession from '../store/useSession';
import { checkUnits, invalid } from '../utils/forms';
import { LeafletMap, type Pin } from '../utils/map';
import { capital, placeProblem, type Place, type Problem } from '../utils/resources';
import throttle from '../utils/throttle';
import useLiveEvents, { LIVE_REFETCH_MS } from '../utils/useLiveEvents';
import useMinWidth from '../utils/useMinWidth';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';

// From this width the resources are a table; below it, labelled cards.
const TABLE_PX = 1024;

type SortKey = 'type' | 'provider' | 'place' | 'units';
const COLUMNS: { key: SortKey; label: string }[] = [
    { key: 'type', label: 'Type' },
    { key: 'provider', label: 'Provider' },
    { key: 'place', label: 'Place' },
    { key: 'units', label: 'Units available' },
];
const sortValue: Record<SortKey, (r: Resource) => string | number> = {
    type: (r) => r.resource_type,
    provider: (r) => r.provider_name.toLowerCase(),
    place: (r) => r.location_name.toLowerCase(),
    units: (r) => r.quantity_available,
};

/** The stock as a person says it: "Empty" at 0 (no invented "Low"), else the number. */
const Units = ({ r }: { r: Resource }) =>
    r.quantity_available === 0 ? (
        <span className="chip bg-warning/10 text-warning">Empty</span>
    ) : (
        <span className="tabular-nums">{r.quantity_available}</span>
    );
const Archived = ({ r }: { r: Resource }) =>
    r.availability === 'archived' ? (
        <span className="chip ml-2 bg-elevated text-muted">Archived</span>
    ) : null;

const EMPTY_DRAFT = {
    provider: '',
    location: '',
    lat: '',
    lng: '',
    type: 'medical' as ResourceType,
    units: '0',
};

/**
 * Every resource: what's in stock where. Both roles read it; an admin also adds resources and
 * changes stock, places and archiving (in the Dialog; the controls aren't rendered for a
 * dispatcher). The type, provider and place filters and the column sort work over the loaded rows
 * ("in this list"); only "Show archived" asks the API again. A table from 1024 px, cards below; a
 * map of the same rows on request.
 */
export default function Resources() {
    usePageTitle('Resources');
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    const table = useMinWidth(TABLE_PX);
    const navigate = useNavigate();
    const [params, setParams] = useSearchParams();
    const mapView = params.get('view') === 'map';
    const [showArchived, setShowArchived] = useState(false);
    const [type, setType] = useState('');
    const [provider, setProvider] = useState('');
    const [place, setPlace] = useState('');
    const [sort, setSort] = useState<{ key: SortKey; up: boolean } | null>(null);
    const [resources, setResources] = useState<Resource[] | null>(null);
    const [providers, setProviders] = useState<Provider[]>([]);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [done, setDone] = useState('');

    const [creating, setCreating] = useState(false);
    const [busy, setBusy] = useState(false);
    const [formError, setFormError] = useState<string | null>(null);
    const [problem, setProblem] = useState<Problem | null>(null);
    const [draft, setDraft] = useState<Place & { type: ResourceType; units: string }>(EMPTY_DRAFT);

    const load = useCallback(async () => {
        setLoadError(null);
        try {
            // The providers fill the admin's forms; a dispatcher has none.
            const [list, provs] = await Promise.all([
                api.listResources(undefined, showArchived),
                isAdmin ? api.listProviders() : Promise.resolve([]),
            ]);
            setResources(list);
            setProviders(provs);
        } catch (e) {
            setLoadError((e as Error).message);
        }
    }, [showArchived, isAdmin]);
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

    const all = resources ?? [];
    const shown = all
        .filter(
            (r) =>
                (!type || r.resource_type === type) &&
                (!provider || r.provider_name === provider) &&
                (!place.trim() ||
                    r.location_name.toLowerCase().includes(place.trim().toLowerCase())),
        )
        .sort((a, b) => {
            if (!sort) return 0; // the API's order
            const [x, y] = [sortValue[sort.key](a), sortValue[sort.key](b)];
            const order = typeof x === 'number' ? x - (y as number) : x.localeCompare(String(y));
            return sort.up ? order : -order;
        });
    const count = (match: (r: Resource) => boolean) => all.filter(match).length;
    const types = resourceTypeValues.filter((t) => all.some((r) => r.resource_type === t));
    const providerNames = [...new Set(all.map((r) => r.provider_name))].sort();
    const sortBy = (key: SortKey) =>
        setSort((s) => (s?.key === key ? { key, up: !s.up } : { key, up: key !== 'units' }));

    const openCreate = () => {
        setDraft(EMPTY_DRAFT);
        setProblem(null);
        setFormError(null);
        setCreating(true);
    };
    const create = async (e: FormEvent) => {
        e.preventDefault();
        const unitsWrong = checkUnits(draft.units, 0);
        const wrong =
            placeProblem(draft) ?? (unitsWrong ? { field: 'units', message: unitsWrong } : null);
        setProblem(wrong as Problem | null);
        if (wrong) return;
        setBusy(true);
        setFormError(null);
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

    const select = (
        id: string,
        label: string,
        value: string,
        onChange: (v: string) => void,
        options: [string, string][],
    ) => (
        <span className="flex min-w-0 items-center gap-1.5">
            <label htmlFor={id} className="shrink-0 text-xs font-medium text-muted">
                {label}
                <span className="sr-only">, in this list</span>
            </label>
            <select
                id={id}
                className="field min-h-9 w-auto max-w-48 py-1 pl-2 pr-8 md:text-sm"
                value={value}
                onChange={(e) => onChange(e.target.value)}
            >
                <option value="">All ({all.length})</option>
                {options.map(([v, text]) => (
                    <option key={v} value={v}>
                        {text}
                    </option>
                ))}
            </select>
        </span>
    );

    const pins = useMemo<Pin[]>(
        () =>
            shown.map((r) => ({
                id: r.id,
                kind: 'resource' as const,
                lat: r.latitude,
                lng: r.longitude,
                label: '',
                name: `${r.provider_name}, ${r.resource_type}, ${r.quantity_available === 0 ? 'empty' : `${r.quantity_available} units`}`,
            })),
        // shown is derived from these
        // eslint-disable-next-line react-hooks/exhaustive-deps
        [resources, type, provider, place, sort],
    );

    const sortIcon = (key: SortKey) => {
        const Icon = sort?.key !== key ? ChevronsUpDown : sort.up ? ArrowUp : ArrowDown;
        return <Icon size={12} aria-hidden="true" />;
    };

    return (
        <AppShell
            title="Resources"
            actions={
                isAdmin && (
                    <button className="btn-primary min-h-10" onClick={openCreate}>
                        <Plus size={16} aria-hidden="true" /> Add a resource
                    </button>
                )
            }
        >
            {/* Each change confirmed politely; there from the start, so it is announced */}
            <p role="status" className={done ? 'notice notice-success' : 'sr-only'}>
                {done}
            </p>

            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <div
                    role="group"
                    aria-label="Show the resources as"
                    className="inline-flex rounded-lg border border-control p-0.5"
                >
                    {(
                        [
                            ['', 'List', List],
                            ['map', 'Map', MapIcon],
                        ] as const
                    ).map(([value, label, Icon]) => {
                        const pressed = mapView === (value === 'map');
                        return (
                            <button
                                key={label}
                                type="button"
                                aria-pressed={pressed}
                                onClick={() =>
                                    setParams(value ? { view: value } : {}, { replace: true })
                                }
                                className={`inline-flex min-h-8 items-center gap-1.5 rounded-md px-2.5 text-sm font-medium ${
                                    pressed ? 'bg-fg/10 text-fg' : 'text-muted hover:text-fg'
                                }`}
                            >
                                <Icon size={14} aria-hidden="true" />
                                {label}
                            </button>
                        );
                    })}
                </div>
                {select(
                    'filter-type',
                    'Type',
                    type,
                    setType,
                    types.map((t) => [t, `${capital(t)} (${count((r) => r.resource_type === t)})`]),
                )}
                {select(
                    'filter-provider',
                    'Provider',
                    provider,
                    setProvider,
                    providerNames.map((n) => [n, `${n} (${count((r) => r.provider_name === n)})`]),
                )}
                <span className="relative flex items-center">
                    <label htmlFor="filter-place" className="sr-only">
                        Place, in this list
                    </label>
                    <Search
                        size={14}
                        aria-hidden="true"
                        className="pointer-events-none absolute left-2.5 text-muted"
                    />
                    <input
                        id="filter-place"
                        type="search"
                        value={place}
                        onChange={(e) => setPlace(e.target.value)}
                        placeholder="Place"
                        autoComplete="off"
                        className="field min-h-9 w-40 py-1 pl-8 md:text-sm"
                    />
                </span>
                <label className="flex min-h-9 cursor-pointer items-center gap-2 text-sm">
                    <input
                        type="checkbox"
                        checked={showArchived}
                        onChange={(e) => setShowArchived(e.target.checked)}
                        className="h-4 w-4"
                    />
                    Show archived
                </label>
            </div>
            <p className="text-xs text-muted">
                Showing {shown.length} of {all.length} resources in this list
                {sort &&
                    ` · sorted by ${COLUMNS.find((c) => c.key === sort.key)!.label.toLowerCase()}, over these rows`}
            </p>

            {loadError && (
                <div role="alert" className="notice notice-danger flex-wrap items-center">
                    <span className="flex-1">Couldn't load the resources: {loadError}</span>
                    <button onClick={load} className="btn-secondary">
                        Try again
                    </button>
                </div>
            )}
            {!resources && !loadError && (
                <p className="text-sm text-muted">
                    Loading resources… (a sleeping server takes about a minute to wake)
                </p>
            )}
            {resources && shown.length === 0 && (
                <p className="card p-6 text-center text-sm text-muted">
                    {all.length === 0
                        ? `No resources${showArchived ? '' : ' (archived ones are hidden)'}.`
                        : 'Nothing in this list matches the filters.'}
                </p>
            )}

            {mapView && resources ? (
                <div role="region" aria-label="Map of the resources" className="space-y-2">
                    <Suspense
                        fallback={
                            <p className="flex h-[60vh] items-center justify-center rounded-lg border border-line text-sm text-muted">
                                Loading the map…
                            </p>
                        }
                    >
                        <LeafletMap
                            pins={pins}
                            onSelect={(pin) => navigate(`/resources/${pin.id}`)}
                            className="h-[60vh] min-h-80"
                        />
                    </Suspense>
                    <p className="text-xs text-muted">
                        Select a resource to open it. The same rows are in List view.
                    </p>
                </div>
            ) : table ? (
                shown.length > 0 && (
                    <table className="w-full border-separate border-spacing-0 text-left text-sm">
                        <caption className="sr-only">
                            Resources in this list. The column buttons sort these rows only.
                        </caption>
                        <thead>
                            <tr>
                                {COLUMNS.map((c) => (
                                    <th
                                        key={c.key}
                                        scope="col"
                                        aria-sort={
                                            sort?.key === c.key
                                                ? sort.up
                                                    ? 'ascending'
                                                    : 'descending'
                                                : undefined
                                        }
                                        className={`sticky top-14 z-10 border-b border-line bg-canvas py-2 pr-3 xl:top-0 ${c.key === 'units' ? 'text-right' : ''}`}
                                    >
                                        <button
                                            type="button"
                                            onClick={() => sortBy(c.key)}
                                            className="inline-flex min-h-8 items-center gap-1 rounded text-xs font-semibold text-muted hover:text-fg"
                                        >
                                            {c.label}
                                            {sortIcon(c.key)}
                                        </button>
                                    </th>
                                ))}
                                {isAdmin && (
                                    <th
                                        scope="col"
                                        className="sticky top-14 z-10 border-b border-line bg-canvas py-2 pl-8 text-xs font-semibold text-muted xl:top-0"
                                    >
                                        Changes
                                    </th>
                                )}
                            </tr>
                        </thead>
                        <tbody>
                            {shown.map((r) => (
                                <tr key={r.id} className="align-middle hover:bg-surface">
                                    <td className="border-b border-line py-2 pr-3">
                                        {capital(r.resource_type)}
                                    </td>
                                    <td className="border-b border-line py-2 pr-3">
                                        <Link
                                            to={`/resources/${r.id}`}
                                            className="rounded font-medium text-fg underline-offset-2 hover:underline focus-visible:underline"
                                        >
                                            {r.provider_name}
                                        </Link>
                                        <Archived r={r} />
                                    </td>
                                    <td className="border-b border-line py-2 pr-3 text-muted">
                                        {r.location_name}
                                    </td>
                                    <td className="border-b border-line py-2 pr-3 text-right">
                                        <Units r={r} />
                                    </td>
                                    {isAdmin && (
                                        <td className="border-b border-line py-2 pl-8">
                                            <ResourceControls
                                                resource={r}
                                                providers={providers}
                                                onDone={changed}
                                                inList
                                            />
                                        </td>
                                    )}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                )
            ) : (
                <ul className="space-y-3" aria-label="Resources in this list">
                    {shown.map((r) => (
                        <li key={r.id} className="card p-4">
                            <h2 className="break-words text-sm font-semibold">
                                <Link to={`/resources/${r.id}`} className="link">
                                    {r.provider_name}
                                </Link>
                                <Archived r={r} />
                            </h2>
                            <dl className="mt-2 grid grid-cols-3 gap-2 text-sm">
                                <div>
                                    <dt className="text-xs text-muted">Type</dt>
                                    <dd>{capital(r.resource_type)}</dd>
                                </div>
                                <div>
                                    <dt className="text-xs text-muted">Place</dt>
                                    <dd className="break-words">{r.location_name}</dd>
                                </div>
                                <div>
                                    <dt className="text-xs text-muted">Units available</dt>
                                    <dd>
                                        <Units r={r} />
                                    </dd>
                                </div>
                            </dl>
                            {isAdmin && (
                                <div className="mt-3">
                                    <ResourceControls
                                        resource={r}
                                        providers={providers}
                                        onDone={changed}
                                        inList
                                    />
                                </div>
                            )}
                        </li>
                    ))}
                </ul>
            )}

            {isAdmin && creating && (
                <Dialog
                    title="Add a resource"
                    onClose={() => !busy && setCreating(false)}
                    busy={busy}
                    wide
                >
                    <form noValidate onSubmit={create} className="grid gap-4 sm:grid-cols-2">
                        <PlaceFields
                            idPrefix="new"
                            value={draft}
                            onChange={(p) => setDraft({ ...draft, ...p })}
                            providers={providers}
                            problem={problem}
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
                                aria-describedby="new-type-hint"
                            >
                                {resourceTypeValues.map((t) => (
                                    <option key={t} value={t}>
                                        {capital(t)}
                                    </option>
                                ))}
                            </select>
                            <p id="new-type-hint" className="mt-1 text-xs text-muted">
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
                                {...invalid(
                                    'new-units-error',
                                    problem?.field === 'units' ? problem.message : null,
                                )}
                            />
                            <FieldError
                                id="new-units-error"
                                problem={problem?.field === 'units' ? problem.message : null}
                            />
                        </div>
                        {formError && (
                            <p role="alert" className="notice notice-danger sm:col-span-2">
                                {formError}
                            </p>
                        )}
                        <div className="sm:col-span-2">
                            <FormActions>
                                <button
                                    type="button"
                                    className="btn-ghost"
                                    onClick={() => setCreating(false)}
                                >
                                    Cancel
                                </button>
                                <button type="submit" className="btn-primary" disabled={busy}>
                                    Add resource
                                </button>
                            </FormActions>
                        </div>
                    </form>
                </Dialog>
            )}
        </AppShell>
    );
}
