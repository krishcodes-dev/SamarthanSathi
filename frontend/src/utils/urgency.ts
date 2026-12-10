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

// The backend sends the level as "U1 - Critical" … "U5 - Minimal"; everything here keys on the code.
const URGENCY: Record<LevelCode, UrgencyStyle> = {
    U1: {
        name: 'Critical',
        label: 'U1 Critical',
        bg: 'bg-red-100',
        text: 'text-red-700',
        border: 'border-red-200',
        bar: 'border-l-red-600',
        icon: AlertOctagon,
    },
    U2: {
        name: 'High',
        label: 'U2 High',
        bg: 'bg-orange-100',
        text: 'text-orange-700',
        border: 'border-orange-200',
        bar: 'border-l-orange-500',
        icon: AlertTriangle,
    },
    U3: {
        name: 'Medium',
        label: 'U3 Medium',
        bg: 'bg-yellow-100',
        text: 'text-yellow-800',
        border: 'border-yellow-200',
        bar: 'border-l-yellow-500',
        icon: AlertCircle,
    },
    U4: {
        name: 'Low',
        label: 'U4 Low',
        bg: 'bg-blue-100',
        text: 'text-blue-700',
        border: 'border-blue-200',
        bar: 'border-l-blue-500',
        icon: Info,
    },
    U5: {
        name: 'Minimal',
        label: 'U5 Minimal',
        bg: 'bg-gray-100',
        text: 'text-gray-600',
        border: 'border-gray-200',
        bar: 'border-l-gray-300',
        icon: CheckCircle,
    },
};

const UNKNOWN: UrgencyStyle = {
    name: 'Unknown',
    label: 'U?',
    bg: 'bg-gray-100',
    text: 'text-gray-600',
    border: 'border-gray-200',
    bar: 'border-l-gray-300',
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
