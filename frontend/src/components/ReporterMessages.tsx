import type { MessageKind, OutboundMessage } from '../api/client';
import RelativeTime from './RelativeTime';

// What each message told the reporter, in plain words (the texts themselves live in the API's
// reporter_messages.py and aren't sent to the dashboard).
const KIND: Record<MessageKind, string> = {
    acknowledgement: 'Report received, with its code',
    in_progress: 'Help is on the way',
    fulfilled: 'The help asked for has been sent',
    cancelled: 'Cancelled',
    duplicate: 'Merged with another report',
    reply: 'Reply',
};

function state(m: OutboundMessage) {
    if (m.state === 'sent') {
        return <span className="text-success">Sent</span>;
    }
    if (m.state === 'failed') {
        return <span className="text-danger">Not sent: {m.last_error ?? 'unknown reason'}</span>;
    }
    return (
        <span className="text-warning">
            {m.attempts > 0 && m.last_error
                ? `Waiting to retry: ${m.last_error}`
                : 'Waiting to send'}
        </span>
    );
}

/** The messages sent to a request's reporter: what each said, when, and whether it went. */
export default function ReporterMessages({ messages }: { messages: OutboundMessage[] }) {
    if (messages.length === 0) {
        return (
            <p className="text-sm text-muted">
                None: this reporter used the web form, or nothing has been sent yet.
            </p>
        );
    }
    return (
        <ul className="divide-y divide-line">
            {messages.map((m) => (
                <li
                    key={m.id}
                    className="flex flex-wrap items-baseline justify-between gap-2 py-2 text-sm"
                >
                    <span>
                        <strong>{KIND[m.kind]}</strong> · {state(m)}
                    </span>
                    <RelativeTime iso={m.sent_at ?? m.created_at} className="text-xs text-muted" />
                </li>
            ))}
        </ul>
    );
}
