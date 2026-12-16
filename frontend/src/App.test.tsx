import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import { AppRoutes } from './App';
import {
    DEMO_NOTICE,
    DEMO_NOTICE_SHORT,
    EMERGENCY_LINE,
    EMERGENCY_NOTICE,
} from './components/DemoBanner';
import { fakeApi } from './test/fakeApi';
import { session } from './test/data';

function renderAt(path: string) {
    render(
        <MemoryRouter initialEntries={[path]}>
            <AppRoutes />
        </MemoryRouter>,
    );
}

test('an unknown URL shows the 404 page with links home and to check a report', () => {
    renderAt('/no-such-page');
    const main = within(screen.getByRole('main'));
    expect(main.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(main.getByRole('link', { name: 'Home' })).toHaveAttribute('href', '/');
    expect(main.getByRole('link', { name: /Check a report/ })).toHaveAttribute('href', '/status');
});

test.each(['/', '/dashboard', '/no-such-page'])('the public-demo notice is shown on %s', (path) => {
    fakeApi(() => ({ status: 200, data: [] })); // the dashboard loads the queue on mount
    renderAt(path);
    const banner = screen.getAllByRole('note')[0];
    expect(banner).toHaveTextContent(DEMO_NOTICE);
    expect(banner).toHaveTextContent(EMERGENCY_NOTICE);
    expect(DEMO_NOTICE).toBe(
        "Public demo · data resets once a day · please don't enter real personal information",
    );
    expect(EMERGENCY_NOTICE).toBe('Not an emergency service. In an emergency, call 112.');
});

test('the report page says it is not an emergency service and links to the bot', () => {
    renderAt('/report');
    const notes = screen.getAllByRole('note');
    expect(notes).toHaveLength(2); // the banner, and the page's own notice above the form
    expect(notes[1]).toHaveTextContent(EMERGENCY_LINE);
    expect(screen.getByRole('link', { name: '@samarthansathi_bot' })).toHaveAttribute(
        'href',
        'https://t.me/samarthansathi_bot',
    );
});

test.each([
    ['/', 'Clarity in crisis · SamarthanSathi'],
    ['/report', 'Report a need · SamarthanSathi'],
    ['/status', 'Check a report · SamarthanSathi'],
    ['/status/K7M2-9QXA', 'Check a report · SamarthanSathi'],
    ['/login', 'Sign in · SamarthanSathi'],
    ['/dashboard', 'Dispatcher dashboard · SamarthanSathi'],
    ['/no-such-page', 'Page not found · SamarthanSathi'],
    ['/resources', 'Resources · SamarthanSathi'],
    ['/resources/22222222-2222-2222-2222-222222222222', 'Resource · SamarthanSathi'], // until it loads
    ['/admin', 'Resources · SamarthanSathi'], // an old link: redirects to /resources
    ['/admin/resources', 'Resources · SamarthanSathi'], // an old link too
    ['/admin/providers', 'Providers · SamarthanSathi'],
    ['/admin/audit', 'Audit log · SamarthanSathi'],
    ['/requests/11111111-1111-1111-1111-111111111111', 'Request · SamarthanSathi'], // until it loads
])('%s has its own page title', async (path, title) => {
    // Signed in as the admin, who may open every page; everything else answers an empty list.
    fakeApi((s) =>
        s.url.endsWith('/auth/refresh')
            ? { status: 200, data: session('admin') }
            : { status: 200, data: [] },
    );
    renderAt(path);
    await waitFor(() => expect(document.title).toBe(title));
});

test('the report page has the labelled report form', () => {
    renderAt('/report');
    expect(screen.getByRole('heading', { level: 1, name: 'Report a need' })).toBeInTheDocument();
    expect(screen.getByLabelText(/What is happening/)).toBeInTheDocument();
});

test('below 768 px the banner is one line, with the rest behind More', async () => {
    renderAt('/');
    const banner = screen.getAllByRole('note')[0];
    expect(within(banner).getByText(DEMO_NOTICE_SHORT)).toHaveClass('md:hidden');
    const more = within(banner).getByRole('button', { name: 'More' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    expect(document.getElementById('demo-notice-more')).toBeNull();
    await userEvent.click(more);
    expect(within(banner).getByRole('button', { name: 'Less' })).toHaveAttribute(
        'aria-expanded',
        'true',
    );
    const rest = document.getElementById('demo-notice-more')!;
    expect(rest).toHaveTextContent('Data resets once a day');
    expect(rest).toHaveTextContent(EMERGENCY_NOTICE);
});
