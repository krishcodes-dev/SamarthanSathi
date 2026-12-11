import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import api, { type AuditEntityType, type AuditLogItem } from '../../api/client';
import RelativeTime from '../../components/RelativeTime';
import ScreenLayout from '../../components/ScreenLayout';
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

/**
 * Every change, newest first, for admins. A log to read, not a queue to work: it doesn't follow
 * the live stream; Refresh reloads the newest page.
 */
export default function AdminAudit() {
    usePageTitle('Audit log');
    const [type, setType] = useState<AuditEntityType | ''>('');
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

    return (
        <ScreenLayout title="Audit log" note={false}>
            <div className="flex flex-wrap items-end gap-3">
                <div>
                    <label htmlFor="audit-type" className="label">
                        Show
                    </label>
                    <select
                        id="audit-type"
                        className="field min-h-11"
                        value={type}
                        onChange={(e) => setType(e.target.value as AuditEntityType | '')}
                    >
                        {TYPES.map((t) => (
                            <option key={t.value} value={t.value}>
                                {t.label}
                            </option>
                        ))}
                    </select>
                </div>
                <button
                    className="btn-secondary ml-auto"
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
            </div>

            {error && (
                <p role="alert" className="notice border-red-200 bg-red-50 text-red-700">
                    Couldn't load the audit log: {error}
                </p>
            )}
            {!items && !error && <p className="text-sm text-gray-600">Loading the audit log…</p>}
            {items?.length === 0 && (
                <p className="card p-6 text-center text-sm text-gray-600">Nothing recorded yet.</p>
            )}

            {items && items.length > 0 && (
                <ol className="card divide-y divide-gray-100" aria-label="Audit events">
                    {items.map((item, i) => {
                        const entry = described[i];
                        return (
                            <li key={item.id} className="space-y-1 p-3 text-sm sm:p-4">
                                <div className="flex flex-wrap items-baseline justify-between gap-2">
                                    <span className="min-w-0 break-words">
                                        <span className="text-gray-600">
                                            {KIND[item.entity_type]}:
                                        </span>{' '}
                                        <Link
                                            to={subjectLink(item)}
                                            className="text-blue-700 underline"
                                        >
                                            {item.entity_label}
                                        </Link>
                                    </span>
                                    <RelativeTime
                                        iso={item.occurred_at}
                                        className="text-xs text-gray-600"
                                    />
                                </div>
                                <p className="break-words text-gray-900">{entry.text}</p>
                                <p className="break-words text-xs text-gray-600">
                                    {entry.actor
                                        ? `by ${entry.actor}`
                                        : isAutomatic(item)
                                          ? 'Automatic'
                                          : 'Not signed in'}
                                </p>
                            </li>
                        );
                    })}
                </ol>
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
        </ScreenLayout>
    );
}
