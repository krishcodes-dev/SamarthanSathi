import type { RequestStatus } from '../api/client';

type StatusStyle = { label: string; chip: string };

// One label and chip colour per lifecycle state (docs/api.md). The label is always text, so the
// colour is never the only cue.
const STATUS: Record<RequestStatus, StatusStyle> = {
    new: { label: 'New', chip: 'bg-blue-50 text-blue-800' },
    in_progress: { label: 'In progress', chip: 'bg-amber-50 text-amber-800' },
    fulfilled: { label: 'Fulfilled', chip: 'bg-green-50 text-green-800' },
    closed: { label: 'Closed', chip: 'bg-gray-100 text-gray-700' },
    cancelled: { label: 'Cancelled', chip: 'bg-red-50 text-red-800' },
    duplicate: { label: 'Duplicate', chip: 'bg-gray-100 text-gray-700' },
};

export function statusStyle(status: RequestStatus): StatusStyle {
    return STATUS[status];
}
