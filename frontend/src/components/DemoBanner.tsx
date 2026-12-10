import { Info } from 'lucide-react';

export const DEMO_NOTICE =
    "Public demo · data resets every night · please don't enter real personal information";

// Shown on every page: the demo's data is public and wiped nightly (gameplan 5.3).
export default function DemoBanner() {
    return (
        <div
            role="note"
            className="flex items-center justify-center gap-2 bg-amber-50 border-b border-amber-200 px-4 py-2 text-center text-sm text-amber-900"
        >
            <Info className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{DEMO_NOTICE}</span>
        </div>
    );
}
