import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import api, { type AuditEntityType, type AuditLogItem } from '../../api/client';
import RelativeTime from '../../components/RelativeTime';
import AppShell from '../../components/AppShell';
import { describeEvents, isAutomatic } from '../../utils/events';
import usePageTitle from '../../utils/usePageTitle';

// A screenful of the newest events; "Load older" fetches the next one.
export const AUDIT_PAGE_SIZE = 50;

const TYPES: { value: AuditEntityType | ''; label: string }[] = [
    { value: '', label: 'Everything' },
    { value: 'request', label: 'Requests' },
    { value: 'resource', label: 'Resources' },
    { value: 'provider', label: 'Providers' },
];

const KIND: Record<AuditEntityType, string> = {
    request: 'Request',
    resource: 'Resource',
    provider: 'Provider',
};

function subjectLink(item: AuditLogItem): string {
    if (item.entity_type === 'request') return `/requests/${item.entity_id}`;
    if (item.entity_type === 'resource') return `/resources/${item.entity_id}`;
    return '/admin/providers';
}

// Each action, in plain words, for the action filter.
const ACTION_LABEL: Record<string, string> = {
    dispatched: 'Dispatch',
    quantity_corrected: 'Quantity correction',
    status_changed: 'Status change',
    resource_created: 'Resource added',
    resource_updated: 'Resource edited',
    stock_changed: 'Stock change',
    resource_archived: 'Resource archived',
    resource_restored: 'Resource restored',
    provider_created: 'Provider added',
    provider_renamed: 'Provider renamed',
};
const actionLabel = (action: string) => {
    const words = ACTION_LABEL[action] ?? action.replace(/_/g, ' ');
    return words[0].toUpperCase() + words.slice(1);
};
const show = (value: unknown) =>
    value === undefined ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value);

/** The fields an event changed, before and after: what its one Details disclosure lists. */
function Details({ item }: { item: AuditLogItem }) {
    const { before = {}, after = {} } = item.changes as {
        before?: Record<string, unknown>;
        after?: Record<string, unknown>;
    };
    const fields = [...new Set([...Object.keys(before), ...Object.keys(after)])];
    if (fields.length === 0) return null;
    return (
        <details className="mt-1 text-xs">
            <summary className="inline-flex min-h-6 cursor-pointer items-center text-muted hover:text-fg">
                Details
            </summary>
            <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 rounded-lg bg-elevated p-2">
                {fields.map((f) => (
                    <div key={f} className="contents">
                        <dt className="text-muted">{f.replace(/_/g, ' ')}</dt>
                        <dd className="break-all font-mono text-fg">
                            {f in before ? `${show(before[f])} → ` : ''}
                            {show(after[f])}
                        </dd>
                    </div>
                ))}
            </dl>
        </details>
    );
}

/**
 * Every change, newest first, for admins. A log to read, not a queue to work: it doesn't follow
 * the live stream; Refresh reloads the newest page. Each entry: when (relative, the exact time in
 * its title), who, what in plain words, and what it was about (the API's label, masked), with the
 * raw fields behind one Details disclosure. "Show" asks the API for one kind; the actor and action
 * filters work over the loaded entries ("in this list"); "Load older" pages back.
 */
export default function AdminAudit() {
    usePageTitle('Audit log');
    const [type, setType] = useState<AuditEntityType | ''>('');
    const [actor, setActor] = useState('');
    const [action, setAction] = useState('');
    const [items, setItems] = useState<AuditLogItem[] | null>(null);
    const [more, setMore] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    // The newest page, or (with beforeId) the next older one added below.
    const fetchPage = useCallback(
        async (beforeId?: number) => {
            setBusy(true);
            setError(null);
            try {
                const page = await api.listAudit(AUDIT_PAGE_SIZE, type || undefined, beforeId);
                setItems((shown) => (beforeId && shown ? [...shown, ...page] : page));
                setMore(page.length === AUDIT_PAGE_SIZE);
            } catch (e) {
                setError((e as Error).message);
            } finally {
                setBusy(false);
            }
        },
        [type],
    );
    useEffect(() => {
        fetchPage();
    }, [fetchPage]);

    // A dispatch names its resource by the label the log gives it.
    const resources = Object.fromEntries(
        (items ?? [])
            .filter((i) => i.resource_label)
            .map((i) => [
                String((i.changes as { after?: { resource_id?: string } }).after?.resource_id),
                i.resource_label as string,
            ]),
    );
    const described = describeEvents(items ?? [], resources);
    const all = (items ?? []).map((item, i) => {
        const entry = described[i];
        const who = entry.actor ?? (isAutomatic(item) ? 'Automatic' : 'Not signed in');
        return { item, entry, who };
    });
    const shown = all.filter(
        (e) => (!actor || e.who === actor) && (!action || e.item.action === action),
    );
    const actors = [...new Set(all.map((e) => e.who))].sort();
    const actions = [...new Set(all.map((e) => e.item.action))].sort();
    const filter = (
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
                className="field min-h-9 w-auto max-w-56 py-1 pl-2 pr-8 md:text-sm"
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

    return (
        <AppShell
            title="Audit log"
            note={false}
            actions={
                <button
                    className="btn-secondary min-h-10"
                    onClick={() => fetchPage()}
                    disabled={busy}
                >
                    <RefreshCw
                        size={16}
                        aria-hidden="true"
                        className={busy ? 'animate-spin' : undefined}
                    />
                    Refresh
                </button>
            }
        >
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <span className="flex items-center gap-1.5">
                    <label htmlFor="audit-type" className="text-xs font-medium text-muted">
                        Show
                    </label>
                    <select
                        id="audit-type"
                        className="field min-h-9 w-auto py-1 pl-2 pr-8 md:text-sm"
                        value={type}
                        onChange={(e) => setType(e.target.value as AuditEntityType | '')}
                    >
                        {TYPES.map((t) => (
                            <option key={t.value} value={t.value}>
                                {t.label}
                            </option>
                        ))}
                    </select>
                </span>
                {/* Filters over nothing would only read "All (0)" */}
                {all.length > 0 &&
                    filter(
                        'audit-actor',
                        'Actor',
                        actor,
                        setActor,
                        actors.map((a) => [a, `${a} (${all.filter((e) => e.who === a).length})`]),
                    )}
                {all.length > 0 &&
                    filter(
                        'audit-action',
                        'Action',
                        action,
                        setAction,
                        actions.map((a) => [
                            a,
                            `${actionLabel(a)} (${all.filter((e) => e.item.action === a).length})`,
                        ]),
                    )}
            </div>
            {/* Nothing loaded: the empty state says so; "Showing 0 of the 0" would only repeat it */}
            {all.length > 0 && (
                <p className="text-xs text-muted">
                    Showing {shown.length} of the {all.length} loaded entries in this list
                    {more ? ' · older ones load below' : ''}
                </p>
            )}

            {error && (
                <p role="alert" className="notice notice-danger">
                    Couldn't load the audit log: {error}
                </p>
            )}
            {!items && !error && <p className="text-sm text-muted">Loading the audit log…</p>}
            {items?.length === 0 && (
                <p className="card p-6 text-center text-sm text-muted">
                    Nothing recorded yet. Dispatches, status changes, stock changes and edits to
                    resources and providers appear here, newest first.
                </p>
            )}
            {items && items.length > 0 && shown.length === 0 && (
                <p className="card p-6 text-center text-sm text-muted">
                    Nothing in this list matches the filters.
                </p>
            )}

            {shown.length > 0 && (
                <div className="card">
                    {/* Column names for the eye from 1024 px; each entry says the same in words */}
                    <div
                        aria-hidden="true"
                        className="hidden border-b border-line px-4 py-2 text-xs font-semibold text-muted lg:grid lg:grid-cols-[7rem_minmax(0,14rem)_minmax(0,1fr)_minmax(0,16rem)] lg:gap-4"
                    >
                        <span>When</span>
                        <span>Actor</span>
                        <span>Action</span>
                        <span>About</span>
                    </div>
                    <ol className="divide-y divide-line" aria-label="Audit events">
                        {shown.map(({ item, entry, who }) => (
                            <li
                                key={item.id}
                                className="grid gap-1 p-3 text-sm sm:px-4 lg:grid-cols-[7rem_minmax(0,14rem)_minmax(0,1fr)_minmax(0,16rem)] lg:gap-4"
                            >
                                <RelativeTime
                                    iso={item.occurred_at}
                                    className="text-xs text-muted lg:pt-0.5"
                                />
                                <span className="truncate text-xs text-muted lg:pt-0.5" title={who}>
                                    {entry.actor ? `by ${entry.actor}` : who}
                                </span>
                                <span className="min-w-0">
                                    <span className="block break-words text-fg">{entry.text}</span>
                                    <Details item={item} />
                                </span>
                                <span className="min-w-0 break-words">
                                    <span className="text-muted">{KIND[item.entity_type]}:</span>{' '}
                                    <Link to={subjectLink(item)} className="link">
                                        {item.entity_label}
                                    </Link>
                                </span>
                            </li>
                        ))}
                    </ol>
                </div>
            )}

            {more && items && (
                <button
                    className="btn-secondary w-full"
                    disabled={busy}
                    onClick={() => fetchPage(items[items.length - 1].id)}
                >
                    Load older
                </button>
            )}
        </AppShell>
    );
}
