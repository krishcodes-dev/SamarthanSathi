import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import { DEMO_ACCOUNTS } from '../auth/demoAccounts';
import LandingPage from './LandingPage';

test('the landing page offers two ways in: report a need, or open the dashboard', () => {
    render(
        <MemoryRouter>
            <LandingPage />
        </MemoryRouter>,
    );
    expect(screen.getByRole('link', { name: /Report a need/ })).toHaveAttribute('href', '/report');
    expect(screen.getByRole('link', { name: 'Open the dispatcher dashboard' })).toHaveAttribute(
        'href',
        '/dashboard',
    );
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Check a report' })).toHaveAttribute('href', '/status');
    const bot = screen.getByRole('link', { name: '@samarthansathi_bot' });
    expect(bot).toHaveAttribute('href', 'https://t.me/samarthansathi_bot');
    expect(bot.closest('p')).toHaveTextContent('Report on Telegram: @samarthansathi_bot');
    expect(bot).toHaveAttribute('rel', 'noopener noreferrer');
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

test('each demo account says in one line what its role can do', () => {
    render(
        <MemoryRouter>
            <LandingPage />
        </MemoryRouter>,
    );
    for (const account of DEMO_ACCOUNTS) expect(screen.getByText(account.can)).toBeInTheDocument();
    expect(DEMO_ACCOUNTS.find((a) => a.role === 'admin')?.can).toMatch(/audit log/);
});
