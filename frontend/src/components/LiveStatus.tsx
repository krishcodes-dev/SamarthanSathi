import { Radio, WifiOff } from 'lucide-react';
import useLiveHealth from '../utils/useLiveHealth';

/**
 * Whether live updates are arriving, next to the account menu: "Live", or "Reconnecting… updates
 * paused" once paused (useLiveHealth). Nothing when no stream is wanted (signed out, a hidden tab,
 * a page without one). Text and an icon, never colour alone; the text changes only when a change
 * outlasts the grace, so only that is announced.
 */
export default function LiveStatus() {
    const { live, paused } = useLiveHealth();
    return (
        <span role="status" className="text-xs">
            {live && (
                <span className="flex items-center gap-1 text-success">
                    <Radio size={14} aria-hidden="true" /> Live
                </span>
            )}
            {paused && (
                <span className="flex items-center gap-1 text-warning">
                    <WifiOff size={14} aria-hidden="true" /> Reconnecting… updates paused
                </span>
            )}
        </span>
    );
}
