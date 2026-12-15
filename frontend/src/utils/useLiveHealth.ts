import { useEffect, useState } from 'react';
import { useLiveState } from './useLiveEvents';

// How long with no open stream before the page says updates are paused. Longer than the planned
// reconnect when the access token expires (a backoff of 0.5–1 s plus the new connection, about
// 1.5–3 s on the live site), so that reconnect never flashes; short enough that a server that is
// really down shows within seconds of it.
export const LIVE_STATUS_GRACE_MS = 10_000;

/**
 * Whether live updates are arriving: `live` while a stream is open (and through a reconnect
 * shorter than the grace), `paused` once none has been open for LIVE_STATUS_GRACE_MS. Both false
 * when no stream is wanted. The queue uses `paused` to label its data as possibly out of date.
 */
export default function useLiveHealth(): { live: boolean; paused: boolean } {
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
    return { live: state === 'live' || (state === 'reconnecting' && !paused), paused };
}
