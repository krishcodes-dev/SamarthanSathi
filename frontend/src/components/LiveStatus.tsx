import { useEffect, useState } from 'react';
import { Radio, WifiOff } from 'lucide-react';
import { useLiveState } from '../utils/useLiveEvents';

// How long with no open stream before the page says updates are paused. Longer than the planned
// reconnect when the access token expires (a backoff of 0.5–1 s plus the new connection, about
// 1.5–3 s on the live site), so that reconnect never flashes; short enough that a server that is
// really down shows within seconds of it.
export const LIVE_STATUS_GRACE_MS = 10_000;

/**
 * Whether live updates are arriving, next to the account menu: "Live" while a stream is open (and
 * through a reconnect shorter than the grace), "Reconnecting… updates paused" once none has been
 * open for LIVE_STATUS_GRACE_MS. Nothing when no stream is wanted (signed out, a hidden tab, a
 * page without one). Text and an icon, never colour alone; the text changes only when a change
 * outlasts the grace, so only that is announced.
 */
export default function LiveStatus() {
    const { state, since } = useLiveState();
    // When the grace timer last fired: the state has been down since `since` for at least the
    // grace if the timer fired after since + grace.
    const [firedAt, setFiredAt] = useState(0);
    const down = state === 'connecting' || state === 'reconnecting';
    useEffect(() => {
        if (!down) return;
        const timer = setTimeout(
            () => setFiredAt(Date.now()),
            Math.max(0, since + LIVE_STATUS_GRACE_MS - Date.now()),
        );
        return () => clearTimeout(timer);
    }, [down, since]);
    const paused = down && firedAt >= since + LIVE_STATUS_GRACE_MS;
    const live = state === 'live' || (state === 'reconnecting' && !paused);

    return (
        <span role="status" className="text-xs">
            {live && (
                <span className="flex items-center gap-1 text-green-800">
                    <Radio size={14} aria-hidden="true" /> Live
                </span>
            )}
            {paused && (
                <span className="flex items-center gap-1 text-amber-800">
                    <WifiOff size={14} aria-hidden="true" /> Reconnecting… updates paused
                </span>
            )}
        </span>
    );
}
