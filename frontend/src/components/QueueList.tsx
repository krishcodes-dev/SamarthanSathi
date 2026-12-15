import { useState, type KeyboardEvent } from 'react';
import { MapPin, MessageSquare } from 'lucide-react';
import type { QueueItem } from '../api/client';
import { needLabel } from '../utils/resources';
import { statusStyle } from '../utils/status';
import { timeAgo } from '../utils/time';
import { urgencyStyle } from '../utils/urgency';
import UrgencyBadge from './UrgencyBadge';

/**
 * The queue, one row per request in the API's order (most urgent first). Each row is a button:
 * click or Enter opens it; the arrow keys, Home and End move between rows, and only one row is in
 * the tab order (the one last focused, else the selected one, else the first). Rows are keyed by
 * id, so a refetch keeps the focused element, and a row is marked selected by aria-current, a bar
 * and the word "Selected", never colour alone.
 */
export default function QueueList({
    rows,
    selectedId,
    heldIds,
    onOpen,
    label = 'Open requests',
}: {
    rows: QueueItem[];
    selectedId: string | null;
    /** Requests with a feedback form open */
    heldIds: string[];
    onOpen: (id: string) => void;
    /** The list's accessible name */
    label?: string;
}) {
    const [focusedId, setFocusedId] = useState<string | null>(null);
    const ids = rows.map((r) => r.id);
    const tabStop = [focusedId, selectedId, ids[0]].find((id) => id && ids.includes(id));

    const move = (e: KeyboardEvent<HTMLUListElement>) => {
        const buttons = [...e.currentTarget.querySelectorAll<HTMLButtonElement>('[data-row]')];
        const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
        const next = {
            ArrowDown: Math.min(at + 1, buttons.length - 1),
            ArrowUp: Math.max(at - 1, 0),
            Home: 0,
            End: buttons.length - 1,
        }[e.key];
        if (next === undefined || at === -1) return;
        e.preventDefault();
        buttons[next].focus();
    };

    return (
        <ul aria-label={label} className="space-y-2" onKeyDown={move}>
            {rows.map((r) => {
                const selected = r.id === selectedId;
                const level = urgencyStyle(r.urgency_level);
                const status = statusStyle(r.status);
                const required = r.requested_quantity;
                const sent = r.fulfilled_quantity;
                return (
                    <li key={r.id}>
                        <button
                            data-row
                            type="button"
                            tabIndex={r.id === tabStop ? 0 : -1}
                            aria-current={selected ? 'true' : undefined}
                            onFocus={() => setFocusedId(r.id)}
                            onClick={() => onOpen(r.id)}
                            className={`block w-full rounded-xl border border-l-4 p-3 text-left ${level.bar} ${
                                selected
                                    ? 'border-y-fg border-r-fg bg-elevated'
                                    : 'border-y-line border-r-line bg-surface hover:bg-elevated'
                            }`}
                        >
                            <span className="flex flex-wrap items-center gap-2">
                                <UrgencyBadge level={r.urgency_level} />
                                <span className="font-semibold text-fg">
                                    {needLabel(r.need_type)}
                                </span>
                                {selected && (
                                    <span className="chip ml-auto bg-fg/10 text-fg">Selected</span>
                                )}
                            </span>
                            <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
                                <span className="flex min-w-0 items-center gap-1">
                                    <MapPin size={14} aria-hidden="true" className="shrink-0" />
                                    <span className="truncate">
                                        {r.extraction?.location || 'Place not identified'}
                                    </span>
                                </span>
                                <time dateTime={r.created_at}>{timeAgo(r.created_at)}</time>
                                <span className={`chip ${status.chip}`}>{status.label}</span>
                                {heldIds.includes(r.id) && (
                                    <span className="chip bg-elevated text-fg">
                                        <MessageSquare size={12} aria-hidden="true" /> Feedback open
                                    </span>
                                )}
                            </span>
                            {required != null && required > 0 && (
                                <span className="mt-2 flex items-center gap-2 text-xs text-muted">
                                    <span
                                        className="h-1.5 flex-1 overflow-hidden rounded-full bg-line"
                                        aria-hidden="true"
                                    >
                                        <span
                                            className="block h-full bg-fg"
                                            style={{
                                                width: `${Math.min(100, (sent / required) * 100)}%`,
                                            }}
                                        />
                                    </span>
                                    <span className="tabular-nums">
                                        {sent} of {required} sent
                                    </span>
                                </span>
                            )}
                        </button>
                    </li>
                );
            })}
        </ul>
    );
}
