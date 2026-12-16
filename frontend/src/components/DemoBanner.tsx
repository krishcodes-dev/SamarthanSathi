import { Info } from 'lucide-react';

export const DEMO_NOTICE =
    "Public demo · data resets once a day · please don't enter real personal information";
// A public bot and form could reach someone in real trouble (gameplan, 2026-12-12).
export const EMERGENCY_NOTICE = 'Not an emergency service. In an emergency, call 112.';
// The same, where a page says it in a line of its own (the landing hero, the report form and its
// receipt).
export const EMERGENCY_LINE = 'Public demo, not monitored. In an emergency in India, call 112.';

// Shown on every page: the demo's data is public and wiped nightly (gameplan 5.3).
export default function DemoBanner() {
    return (
        // A landmark of its own, so no content sits outside one (axe's region rule).
        <aside aria-label="Demo notice">
            <div
                role="note"
                className="flex items-center justify-center gap-2 bg-warning/10 border-b border-warning/30 px-4 py-2 text-center text-sm text-fg"
            >
                <Info className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                    {DEMO_NOTICE} · <strong className="font-semibold">{EMERGENCY_NOTICE}</strong>
                </span>
            </div>
        </aside>
    );
}
