import { timeAgo } from '../utils/time';

/** "5 min ago", with the exact time on hover and for screen readers' dateTime. */
export default function RelativeTime({ iso, className }: { iso: string; className?: string }) {
    return (
        <time dateTime={iso} title={new Date(iso).toLocaleString()} className={className}>
            {timeAgo(iso)}
        </time>
    );
}
