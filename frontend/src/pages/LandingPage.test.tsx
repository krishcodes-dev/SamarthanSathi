import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import LandingPage from './LandingPage';

test('landing page links to the dashboard', () => {
    render(
        <MemoryRouter>
            <LandingPage />
        </MemoryRouter>,
    );
    expect(screen.getByRole('link', { name: 'Launch System' })).toHaveAttribute(
        'href',
        '/dashboard',
    );
});

test.each([
    '99.9%',
    'Uptime',
    'Low Latency',
    'milliseconds',
    'Explanable',
    'WhatsApp',
    'SMS',
    'trained',
    'Zero latency',
    'PostGIS',
])('the landing page makes no claim it can not back: %s', (phrase) => {
    const { container } = render(
        <MemoryRouter>
            <LandingPage />
        </MemoryRouter>,
    );
    expect(container).not.toHaveTextContent(phrase);
});
