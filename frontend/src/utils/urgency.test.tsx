import { render, screen } from '@testing-library/react';
import { describe, expect, test } from 'vitest';
import type { PreviewResponse } from '../api/client';
import ConfirmationDialog from '../components/ConfirmationDialog';
import UrgencyBadge from '../components/UrgencyBadge';
import { levelCode, urgencyStyle } from './urgency';

const SENT = ['U1 - Critical', 'U2 - High', 'U3 - Medium', 'U4 - Low', 'U5 - Minimal'];

describe('levelCode', () => {
    test.each(SENT)('reads the code from what the backend sends: %s', (level) => {
        expect(levelCode(level)).toBe(level.slice(0, 2));
    });
    test.each(['U1', 'u2'])('accepts a bare code: %s', (level) => {
        expect(levelCode(level)).toBe(level.toUpperCase());
    });
    test.each([undefined, null, '', 'U9 - Weird', 'Critical'])('unknown: %s', (level) => {
        expect(levelCode(level)).toBeNull();
        expect(urgencyStyle(level).label).toBe('U?');
    });
});

test.each([
    ['U1 - Critical', 'U1 Critical', 'bg-u1/10'],
    ['U4 - Low', 'U4 Low', 'bg-u4/10'],
])('the badge styles %s from its code', (level, label, bg) => {
    render(<UrgencyBadge level={level} />);
    expect(screen.getByText(label).parentElement).toHaveClass(bg);
});

const preview = (level: string): PreviewResponse => ({
    preview_id: 'p',
    raw_text: 'text',
    flags: [],
    extraction: { need_type: 'medical', location: 'Bandra Station' },
    urgency_analysis: { score: 90, level, reasoning: [], confidence: 1 },
});

test.each([
    ['U1 - Critical', 'U1 Critical', 'bg-u1/10'],
    ['U2 - High', 'U2 High', 'bg-u2/10'],
    ['U5 - Minimal', 'U5 Minimal', 'bg-u5/10'],
])('the confirmation dialog shows %s as its code and name', (level, label, bg) => {
    render(
        <ConfirmationDialog
            requestData={preview(level)}
            onConfirm={async () => {}}
            onCorrect={async () => {}}
            onClose={() => {}}
        />,
    );
    // The badge: the code, the exact label and the icon, on its tint.
    expect(screen.getByText(label).parentElement).toHaveClass(bg);
    expect(screen.getByText(label).parentElement!.querySelector('svg')).not.toBeNull();
});
