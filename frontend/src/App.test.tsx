import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import { AppRoutes } from './App';
import { DEMO_NOTICE } from './components/DemoBanner';
import { fakeApi } from './test/fakeApi';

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
    ['/admin', 'Admin · Resources · SamarthanSathi'], // redirects to the resources tab
    ['/admin/resources', 'Admin · Resources · SamarthanSathi'],
    ['/admin/providers', 'Admin · Providers · SamarthanSathi'],
    ['/requests/11111111-1111-1111-1111-111111111111', 'Request · SamarthanSathi'], // until it loads
])('%s has its own page title', (path, title) => {
    fakeApi(() => ({ status: 200, data: [] }));
    renderAt(path);
    expect(document.title).toBe(title);
});

test('the report page has the labelled report form', () => {
    renderAt('/report');
    expect(screen.getByRole('heading', { level: 1, name: 'Report a need' })).toBeInTheDocument();
    expect(screen.getByLabelText(/What is happening/)).toBeInTheDocument();
});
