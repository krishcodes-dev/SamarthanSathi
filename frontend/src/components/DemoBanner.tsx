import { useState } from 'react';
import { ChevronDown, Info } from 'lucide-react';

export const DEMO_NOTICE =
    "Public demo · data resets once a day · please don't enter real personal information";
// A public bot and form could reach someone in real trouble (gameplan, 2026-12-12).
export const EMERGENCY_NOTICE = 'Not an emergency service. In an emergency, call 112.';
// The same, where a page says it in a line of its own (the landing hero, the report form and its
// receipt).
export const EMERGENCY_LINE = 'Public demo, not monitored. In an emergency in India, call 112.';
// The banner below 768 px, in one line: the demo and 112 stay in it; the rest is behind "More".
export const DEMO_NOTICE_SHORT = 'Public demo · not an emergency service · call 112';

// Shown on every page: the demo's data is public and wiped nightly (gameplan 5.3).
export default function DemoBanner() {
    const [more, setMore] = useState(false);
    return (
        // A landmark of its own, so no content sits outside one (axe's region rule).
        <aside aria-label="Demo notice">
            <div
                role="note"
                className="border-b border-warning/30 bg-warning/10 px-3 py-2 text-center text-xs text-fg md:px-4 md:text-sm"
            >
                <div className="flex items-center justify-center gap-2">
                    <Info className="hidden h-4 w-4 shrink-0 md:block" aria-hidden="true" />
                    <span className="hidden md:inline">
                        {DEMO_NOTICE} ·{' '}
                        <strong className="font-semibold">{EMERGENCY_NOTICE}</strong>
                    </span>
                    <span className="md:hidden">{DEMO_NOTICE_SHORT}</span>
                    <button
                        type="button"
                        aria-expanded={more}
                        aria-controls="demo-notice-more"
                        onClick={() => setMore(!more)}
                        className="inline-flex min-h-6 shrink-0 items-center gap-0.5 rounded font-semibold underline underline-offset-2 md:hidden"
                    >
                        {more ? 'Less' : 'More'}
                        <ChevronDown
                            size={14}
                            aria-hidden="true"
                            className={more ? 'rotate-180' : undefined}
                        />
                    </button>
                </div>
                {more && (
                    <p id="demo-notice-more" className="mt-1 text-left md:hidden">
                        Data resets once a day: please don't enter real personal information.{' '}
                        <strong className="font-semibold">{EMERGENCY_NOTICE}</strong>
                    </p>
                )}
            </div>
        </aside>
    );
}
