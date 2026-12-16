import { useEffect, useState, type KeyboardEvent } from 'react';
import { MapPin, MessageSquare } from 'lucide-react';
import type { QueueItem } from '../api/client';
import { needLabel } from '../utils/resources';
import { statusStyle } from '../utils/status';
import { timeAgo } from '../utils/time';
import { urgencyStyle } from '../utils/urgency';
import UrgencyBadge from './UrgencyBadge';
import { JUST_IN_MS } from '../store/useStore';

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
    arrivedAt = {},
}: {
    rows: QueueItem[];
    selectedId: string | null;
    /** Requests with a feedback form open */
    heldIds: string[];
    onOpen: (id: string) => void;
    /** The list's accessible name */
    label?: string;
    /** When rows that arrived since the queue loaded came in: they say "Just in" for a minute */
    arrivedAt?: Record<string, number>;
}) {
    const [focusedId, setFocusedId] = useState<string | null>(null);
    // Redraw when the next "Just in" chip is due to go.
    const [now, setNow] = useState(() => Date.now());
    const due = Object.values(arrivedAt)
        .map((at) => at + JUST_IN_MS)
        .filter((end) => end > now);
    const next = due.length ? Math.min(...due) : null;
    useEffect(() => {
        if (next === null) return;
        const timer = setTimeout(() => setNow(Date.now()), next - Date.now());
        return () => clearTimeout(timer);
    }, [next]);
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
        <ul aria-label={label} className="space-y-1" onKeyDown={move}>
            {rows.map((r) => {
                const selected = r.id === selectedId;
                const level = urgencyStyle(r.urgency_level);
                const status = statusStyle(r.status);
                const required = r.requested_quantity;
                const sent = r.fulfilled_quantity;
                const place = r.extraction?.location || 'Place not identified';
                // How long ago it arrived, while that is under a minute
                const age = r.id in arrivedAt ? now - arrivedAt[r.id] : null;
                const justIn = age !== null && age < JUST_IN_MS ? Math.max(0, age) : null;
                return (
                    <li key={r.id}>
                        <button
                            data-row
                            type="button"
                            tabIndex={r.id === tabStop ? 0 : -1}
                            aria-current={selected ? 'true' : undefined}
                            onFocus={() => setFocusedId(r.id)}
                            onClick={() => onOpen(r.id)}
                            className={`block w-full rounded-lg border border-l-4 px-3 py-2 text-left ${level.bar} ${
                                selected
                                    ? 'border-y-fg border-r-fg bg-elevated'
                                    : 'border-y-line border-r-line bg-surface hover:bg-elevated'
                            }`}
                        >
                            {/* Line 1: urgency, need, and how much has been sent */}
                            <span className="flex items-center gap-2">
                                <UrgencyBadge level={r.urgency_level} small />
                                <span className="truncate text-sm font-semibold text-fg">
                                    {needLabel(r.need_type)}
                                </span>
                                {justIn !== null && (
                                    // Fades over its minute (not under reduced motion), then goes.
                                    <span
                                        className="chip just-in shrink-0 bg-info/10 text-info"
                                        style={{ animationDelay: `-${justIn}ms` }}
                                    >
                                        Just in
                                    </span>
                                )}
                                {selected && (
                                    <span className="chip bg-fg/10 text-fg">Selected</span>
                                )}
                                {required != null && required > 0 && (
                                    <span className="ml-auto shrink-0 text-xs tabular-nums text-muted">
                                        {sent} of {required} sent
                                    </span>
                                )}
                            </span>
                            {/* Line 2: place · age · status; a long place ends in an ellipsis
                                (the row's name and the title keep it whole) */}
                            <span className="mt-1 flex min-w-0 items-center gap-1.5 text-xs text-muted">
                                <MapPin size={12} aria-hidden="true" className="shrink-0" />
                                <span className="min-w-0 truncate" title={place}>
                                    {place}
                                </span>
                                <span aria-hidden="true">·</span>
                                <time dateTime={r.created_at} className="shrink-0">
                                    {timeAgo(r.created_at)}
                                </time>
                                <span aria-hidden="true">·</span>
                                <span className={`chip shrink-0 py-0 ${status.chip}`}>
                                    {status.label}
                                </span>
                                {heldIds.includes(r.id) && (
                                    <span className="chip shrink-0 bg-elevated py-0 text-fg">
                                        <MessageSquare size={12} aria-hidden="true" /> Feedback open
                                    </span>
                                )}
                            </span>
                            {/* The thin bar only once something has been sent */}
                            {required != null && required > 0 && sent > 0 && (
                                <span
                                    className="mt-1.5 block h-1 overflow-hidden rounded-full bg-line"
                                    aria-hidden="true"
                                >
                                    <span
                                        className="block h-full bg-fg"
                                        style={{
                                            width: `${Math.min(100, (sent / required) * 100)}%`,
                                        }}
                                    />
                                </span>
                            )}
                        </button>
                    </li>
                );
            })}
        </ul>
    );
}
