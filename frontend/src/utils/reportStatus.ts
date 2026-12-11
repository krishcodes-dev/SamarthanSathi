import type { RequestStatus } from '../api/client';

// What the public status page says for each status, in one place: plain words for a reporter, not
// the dashboard's labels. The lookup never returns duplicate (a merged report shows the status of
// the one it repeats); its sentence is here only so every status has one.
export const STATUS_SENTENCE: Record<RequestStatus, string> = {
    new: 'Received, waiting for a dispatcher.',
    in_progress: 'Help is on the way.',
    fulfilled: 'The help asked for has been sent.',
    closed: 'Closed: a dispatcher has finished with this report.',
    cancelled: 'Cancelled by a dispatcher.',
    duplicate: 'Merged with another report of the same need.',
};

export const MERGED_NOTE =
    'This need was also reported by someone else, so the two reports were merged. This is where it stands:';

// After a report is sent: what happens next, in one line.
export const NEXT_STEP =
    'A dispatcher sees it in their queue, most urgent first. Keep this code to check on it.';
