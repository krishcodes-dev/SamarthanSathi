import { Link } from 'react-router-dom';
import RelativeTime from './RelativeTime';
import type { TimelineEntry } from '../utils/events';

/** A detail page's history, newest first: what changed, who did it (on a manual change), when. */
export default function Timeline({ entries, empty }: { entries: TimelineEntry[]; empty: string }) {
    if (entries.length === 0) return <p className="text-sm text-gray-600">{empty}</p>;
    return (
        <ol className="space-y-2">
            {entries.map((entry) => (
                <li
                    key={entry.id}
                    className="flex flex-wrap items-baseline justify-between gap-2 border-l-2 border-gray-300 pl-3 text-sm"
                >
                    <span className="break-words">
                        {entry.text}
                        {entry.linkTo && (
                            <>
                                {' '}
                                <Link
                                    to={`/requests/${entry.linkTo}`}
                                    className="text-blue-700 underline"
                                >
                                    (#{entry.linkTo.slice(0, 8)})
                                </Link>
                            </>
                        )}
                        {entry.actor && (
                            <span className="block text-xs text-gray-600">by {entry.actor}</span>
                        )}
                    </span>
                    <RelativeTime iso={entry.at} className="text-xs text-gray-600" />
                </li>
            ))}
        </ol>
    );
}
