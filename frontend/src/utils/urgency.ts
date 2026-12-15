import { AlertCircle, AlertOctagon, AlertTriangle, CheckCircle, Info } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export type LevelCode = 'U1' | 'U2' | 'U3' | 'U4' | 'U5';
type UrgencyStyle = {
    name: string;
    label: string;
    bg: string;
    text: string;
    border: string;
    bar: string; // the card's left edge: a second cue, never the only one
    icon: LucideIcon;
};

// The colours are the urgency tokens (index.css): the hue as text, a 10 % tint behind it.
// The backend sends the level as "U1 - Critical" … "U5 - Minimal"; everything here keys on the code.
const URGENCY: Record<LevelCode, UrgencyStyle> = {
    U1: {
        name: 'Critical',
        label: 'U1 Critical',
        bg: 'bg-u1/10',
        text: 'text-u1',
        border: 'border-u1/30',
        bar: 'border-l-u1',
        icon: AlertOctagon,
    },
    U2: {
        name: 'High',
        label: 'U2 High',
        bg: 'bg-u2/10',
        text: 'text-u2',
        border: 'border-u2/30',
        bar: 'border-l-u2',
        icon: AlertTriangle,
    },
    U3: {
        name: 'Medium',
        label: 'U3 Medium',
        bg: 'bg-u3/10',
        text: 'text-u3',
        border: 'border-u3/30',
        bar: 'border-l-u3',
        icon: AlertCircle,
    },
    U4: {
        name: 'Low',
        label: 'U4 Low',
        bg: 'bg-u4/10',
        text: 'text-u4',
        border: 'border-u4/30',
        bar: 'border-l-u4',
        icon: Info,
    },
    U5: {
        name: 'Minimal',
        label: 'U5 Minimal',
        bg: 'bg-u5/10',
        text: 'text-u5',
        border: 'border-u5/30',
        bar: 'border-l-u5',
        icon: CheckCircle,
    },
};

const UNKNOWN: UrgencyStyle = {
    name: 'Unknown',
    label: 'U?',
    bg: 'bg-elevated',
    text: 'text-muted',
    border: 'border-line',
    bar: 'border-l-line',
    icon: Info,
};

/** "U1 - Critical" (what the backend sends) or "U1" → "U1"; anything else → null. */
export function levelCode(level: string | null | undefined): LevelCode | null {
    const code = level?.trim().slice(0, 2).toUpperCase();
    return code && code in URGENCY ? (code as LevelCode) : null;
}

export function urgencyStyle(level: string | null | undefined): UrgencyStyle {
    const code = levelCode(level);
    return code ? URGENCY[code] : UNKNOWN;
}
