import type { RequestStatus } from '../api/client';

type StatusStyle = { label: string; chip: string };

// One label and chip colour per lifecycle state (docs/api.md). The label is always text, so the
// colour is never the only cue.
const STATUS: Record<RequestStatus, StatusStyle> = {
    new: { label: 'New', chip: 'bg-info/10 text-info' },
    in_progress: { label: 'In progress', chip: 'bg-warning/10 text-warning' },
    fulfilled: { label: 'Fulfilled', chip: 'bg-success/10 text-success' },
    closed: { label: 'Closed', chip: 'bg-elevated text-muted' },
    cancelled: { label: 'Cancelled', chip: 'bg-danger/10 text-danger' },
    duplicate: { label: 'Duplicate', chip: 'bg-elevated text-muted' },
};

export function statusStyle(status: RequestStatus): StatusStyle {
    return STATUS[status];
}
