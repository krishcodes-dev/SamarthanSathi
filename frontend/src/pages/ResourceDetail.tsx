import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import api, {
    type AuditEvent,
    type Provider,
    type Resource,
    type ResourceDispatch,
} from '../api/client';
import LoadingSpinner from '../components/LoadingSpinner';
import PageHeader from '../components/PageHeader';
import RelativeTime from '../components/RelativeTime';
import ResourceControls from '../components/ResourceControls';
import { AVAILABILITY, capital } from '../utils/resources';
import Section from '../components/Section';
import Timeline from '../components/Timeline';
import { AdminNote } from '../components/ScreenLayout';
import useSession from '../store/useSession';
import { describeEvents } from '../utils/events';
import useLiveEvents from '../utils/useLiveEvents';
import usePageTitle from '../utils/usePageTitle';
import useRefetchOnReturn from '../utils/useRefetchOnReturn';

type Loaded = {
    resource: Resource;
    dispatches: ResourceDispatch[];
    events: AuditEvent[];
    providers: Provider[];
};

async function fetchResource(id: string, isAdmin: boolean): Promise<Loaded> {
    const [resource, dispatches, events, providers] = await Promise.all([
        api.getResource(id),
        api.getResourceDispatches(id),
        api.getResourceEvents(id),
        // The providers fill the admin's edit form; a dispatcher has none.
        isAdmin ? api.listProviders() : Promise.resolve([]),
    ]);
    return { resource, dispatches, events, providers };
}

/** One resource: what it is, where its units went, and its history. Both roles; admins also
 * change it here. */
export default function ResourceDetail() {
    const { id = '' } = useParams();
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    const [data, setData] = useState<Loaded | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [done, setDone] = useState<string | null>(null);

    const load = useCallback(
        () =>
            fetchResource(id, isAdmin).then(
                (loaded) => {
                    setData(loaded);
                    setError(null);
                },
                (e: Error) => setError(e.message),
            ),
        [id, isAdmin],
    );
    useEffect(() => {
        load();
    }, [load]);
    useRefetchOnReturn(load);
    // A dispatch or an admin's change to this resource: show it. A stream opening reloads too:
    // anything sent while no stream was open was missed.
    useLiveEvents(
        useCallback(
            (event) => {
                if (event.kind === 'resource_changed' && event.id === id) load();
            },
            [id, load],
        ),
        load,
    );

    const current = data?.resource.id === id ? data : null;
    const r = current?.resource;
    const title = r ? `${capital(r.resource_type)} · ${r.provider_name}` : 'Resource';
    usePageTitle(title);

    if (!current || !r) {
        return (
            <>
                <PageHeader title="Resource" back="/resources" backLabel="Back to the resources" />
                <main className="mx-auto max-w-3xl px-4 py-6">
                    {error ? (
                        <div
                            role="alert"
                            className="notice flex-wrap items-center border-red-200 bg-red-50 text-red-700"
                        >
                            <span className="flex-1">
                                <strong>Couldn't load this resource.</strong> {error}
                            </span>
                            <button onClick={load} className="btn-secondary">
                                Try again
                            </button>
                        </div>
                    ) : (
                        <LoadingSpinner text="Loading the resource… (a sleeping server takes about a minute to wake)" />
                    )}
                </main>
            </>
        );
    }

    const availability = AVAILABILITY[r.availability];
    return (
        <>
            <PageHeader title={title} back="/resources" backLabel="Back to the resources" />
            <main className="mx-auto max-w-3xl space-y-4 px-4 py-6">
                <AdminNote />
                {error && (
                    <p role="alert" className="notice border-red-200 bg-red-50 text-red-700">
                        Couldn't refresh: {error}
                    </p>
                )}
                {done && (
                    <p role="status" className="notice border-green-200 bg-green-50 text-green-800">
                        {done}
                    </p>
                )}

                <section className="card p-4 sm:p-5" aria-label="Summary">
                    <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
                        <div>
                            <dt className="text-xs text-gray-600">Type</dt>
                            <dd>{capital(r.resource_type)}</dd>
                        </div>
                        <div>
                            <dt className="text-xs text-gray-600">Provider</dt>
                            <dd className="break-words">{r.provider_name}</dd>
                        </div>
                        <div>
                            <dt className="text-xs text-gray-600">Place</dt>
                            <dd className="break-words">
                                {r.location_name} ({r.latitude}, {r.longitude})
                            </dd>
                        </div>
                        <div>
                            <dt className="text-xs text-gray-600">Stock</dt>
                            <dd className="flex items-center gap-2">
                                <span className="font-medium">{r.quantity_available} units</span>
                                <span className={`chip ${availability.chip}`}>
                                    {availability.label}
                                </span>
                            </dd>
                        </div>
                    </dl>
                    {isAdmin && (
                        <ResourceControls
                            resource={r}
                            providers={current.providers}
                            onDone={async (message) => {
                                setDone(message);
                                await load();
                            }}
                        />
                    )}
                </section>

                <Section title="Dispatches">
                    {current.dispatches.length === 0 ? (
                        <p className="text-sm text-gray-600">Nothing sent from here yet.</p>
                    ) : (
                        <ul className="divide-y divide-gray-100">
                            {current.dispatches.map((d) => (
                                <li key={d.dispatch_id} className="py-2 text-sm">
                                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                                        <span>
                                            <strong>
                                                {d.quantity_dispatched} unit
                                                {d.quantity_dispatched === 1 ? '' : 's'}
                                            </strong>{' '}
                                            to{' '}
                                            <Link
                                                to={`/requests/${d.request_id}`}
                                                className="text-blue-700 underline"
                                            >
                                                {d.request_label}
                                            </Link>
                                        </span>
                                        <RelativeTime
                                            iso={d.dispatched_at}
                                            className="text-xs text-gray-600"
                                        />
                                    </div>
                                    {d.notes && (
                                        <p className="break-words text-xs text-gray-600">
                                            {d.notes}
                                        </p>
                                    )}
                                </li>
                            ))}
                        </ul>
                    )}
                </Section>

                <Section title="Timeline">
                    <Timeline
                        entries={describeEvents(current.events)}
                        empty="No changes recorded yet."
                    />
                </Section>
            </main>
        </>
    );
}
