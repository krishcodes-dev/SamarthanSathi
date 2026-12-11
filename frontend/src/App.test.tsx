import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import { AppRoutes } from './App';
import { DEMO_NOTICE } from './components/DemoBanner';
import { fakeApi } from './test/fakeApi';
import { session } from './test/data';

function renderAt(path: string) {
    render(
        <MemoryRouter initialEntries={[path]}>
            <AppRoutes />
        </MemoryRouter>,
    );
}

test('an unknown URL shows the 404 page with links back', () => {
    renderAt('/no-such-page');
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Dashboard' })).toHaveAttribute('href', '/dashboard');
});

test.each(['/', '/dashboard', '/no-such-page'])('the public-demo notice is shown on %s', (path) => {
    fakeApi(() => ({ status: 200, data: [] })); // the dashboard loads the queue on mount
    renderAt(path);
    expect(screen.getByRole('note')).toHaveTextContent(DEMO_NOTICE);
    expect(DEMO_NOTICE).toBe(
        "Public demo · data resets every night · please don't enter real personal information",
    );
});

test.each([
    ['/', 'Crisis request triage for Mumbai · SamarthanSathi'],
    ['/report', 'Report a need · SamarthanSathi'],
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
