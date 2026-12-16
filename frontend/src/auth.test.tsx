import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, expect, test, vi } from 'vitest';
import { AppRoutes } from './App';
import { safeNext } from './auth/paths';
import { DEMO_ACCOUNTS, SESSION_NOTICE } from './auth/demoAccounts';
import useSession from './store/useSession';
import { WAKE_NOTICE_MS } from './store/useStore';
import { fakeApi, type Sent } from './test/fakeApi';
import { REQUEST_ID, crisisRequest, session } from './test/data';
import { apiClient, setAccessToken, type Role } from './api/client';

afterEach(() => {
    vi.useRealTimers();
});

const path = (s: Sent) => `${s.method} ${s.url.replace(/^.*?(\/api\/v1|(?=\/health))/, '')}`;

function Where() {
    const location = useLocation();
    return <output data-testid="where">{location.pathname + location.search}</output>;
}

function renderAt(at: string) {
    render(
        <MemoryRouter initialEntries={[at]}>
            <AppRoutes />
            <Where />
        </MemoryRouter>,
    );
}

const where = () => screen.getByTestId('where').textContent;

/** A server with a session cookie for `role` (or none), and an empty queue. */
function serve(
    role: Role | null,
    extra: (s: Sent) => { status: number; data: unknown } | void = () => {},
) {
    return fakeApi((s) => {
        const answer = extra(s);
        if (answer) return answer;
        if (path(s) === 'POST /auth/refresh')
            return role
                ? { status: 200, data: session(role) }
                : { status: 401, data: { detail: 'Not signed in' } };
        if (path(s) === 'POST /auth/login') return { status: 200, data: session('dispatcher') };
        if (path(s) === 'POST /auth/logout') return { status: 204, data: '' };
        if (path(s) === 'GET /health') return { status: 200, data: { status: 'healthy' } };
        return { status: 200, data: [] };
    });
}

// ----- restoring the session -----

test('on load the app refreshes once, with the cookie, and the page then uses the token', async () => {
    const sent = serve('dispatcher');
    renderAt('/dashboard');
    expect(
        await screen.findByRole('heading', { name: 'Dispatcher dashboard' }),
    ).toBeInTheDocument();
    await waitFor(() => expect(sent.some((s) => path(s) === 'GET /requests/queue')).toBe(true));

    const refreshes = sent.filter((s) => path(s) === 'POST /auth/refresh');
    expect(refreshes).toHaveLength(1); // StrictMode or not, one request
    expect(refreshes[0].withCredentials).toBe(true);
    expect(sent.find((s) => path(s) === 'GET /requests/queue')?.auth).toBe(
        'Bearer token-dispatcher',
    );
});

test('the waking message shows while the refresh waits on a sleeping server', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let wake: () => void = () => {};
    serve('dispatcher', (s) => {
        if (path(s) === 'POST /auth/refresh') {
            // Held open, as Render holds a request while the server boots.
            return new Promise((resolve) => {
                wake = () => resolve({ status: 200, data: session('dispatcher') });
            }) as never;
        }
    });
    renderAt('/dashboard');
    expect(screen.getByText('Checking your sign-in…')).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(WAKE_NOTICE_MS + 100));
    expect(screen.getByText(/Waking the server/)).toBeInTheDocument();

    await act(async () => wake());
    expect(
        await screen.findByRole('heading', { name: 'Dispatcher dashboard' }),
    ).toBeInTheDocument();
});

// ----- one refresh and one retry on a 401 -----

test('a 401 triggers one refresh and one retry with the new token', async () => {
    let refreshes = 0;
    const sent = serve(null, (s) => {
        if (path(s) === 'POST /auth/refresh') {
            refreshes += 1;
            return { status: 200, data: session('dispatcher', `token-${refreshes}`) };
        }
        // The first queue call carries a token that has just expired.
        if (path(s) === 'GET /requests/queue' && s.auth === 'Bearer token-1')
            return { status: 401, data: { detail: 'Your session has expired' } };
    });
    renderAt('/dashboard');
    await waitFor(() => expect(refreshes).toBe(2));
    const queue = sent.filter((s) => path(s) === 'GET /requests/queue').map((s) => s.auth);
    await waitFor(() => expect(queue.length).toBe(2));
    expect(sent.filter((s) => path(s) === 'GET /requests/queue').map((s) => s.auth)).toEqual([
        'Bearer token-1',
        'Bearer token-2',
    ]);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(where()).toBe('/dashboard');
});

test('calls that 401 at the same moment share one refresh, then each retries', async () => {
    // Two refreshes of one cookie from one tab would be wasted work, and past the server's grace
    // window would look like reuse (ADR 0027).
    let refreshes = 0;
    let finish: () => void = () => {};
    const sent = fakeApi((s) => {
        if (path(s) === 'POST /auth/refresh') {
            refreshes += 1;
            // Held open until both calls have had their 401, so they really overlap.
            return new Promise((resolve) => {
                finish = () => resolve({ status: 200, data: session('dispatcher', 'token-new') });
            });
        }
        if (s.auth !== 'Bearer token-new')
            return { status: 401, data: { detail: 'Your session has expired' } };
        return { status: 200, data: [] };
    });
    setAccessToken('token-old');
    const calls = Promise.all([apiClient.get('/requests/queue'), apiClient.get('/resources')]);
    const expired = () =>
        sent.filter((s) => s.auth === 'Bearer token-old' && path(s) !== 'POST /auth/refresh');
    await waitFor(() => expect(expired()).toHaveLength(2));
    await waitFor(() => expect(refreshes).toBe(1));
    finish();
    await calls;

    expect(refreshes).toBe(1);
    const retried = sent.filter((s) => s.auth === 'Bearer token-new').map(path);
    expect(retried.sort()).toEqual(['GET /requests/queue', 'GET /resources']);
});

// 401: the cookie was refused. 204: no cookie was sent at all (the server's "not signed in").
test.each([
    [401, { detail: 'Your session has ended' }],
    [204, ''],
])(
    'when the refresh fails too (a %s), the user goes to /login with the way back',
    async (status, data) => {
        // Signed in on load, then the cookie is gone by the time the queue 401s.
        let first = true;
        fakeApi((s) => {
            if (path(s) === 'POST /auth/refresh') {
                const ok = first;
                first = false;
                return ok ? { status: 200, data: session('dispatcher') } : { status, data };
            }
            if (path(s) === 'GET /requests/queue')
                return { status: 401, data: { detail: 'Your session has expired' } };
            return { status: 200, data: { status: 'healthy' } };
        });
        renderAt('/dashboard');
        expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
        expect(where()).toBe('/login?next=%2Fdashboard');
        expect(useSession.getState()).toMatchObject({ status: 'signedOut', user: null });
    },
);

// ----- redirects -----

test('a signed-out visitor to a request goes to /login, and back to it after signing in', async () => {
    const sent = serve(null, (s) => {
        if (path(s) === `GET /requests/${REQUEST_ID}`)
            return { status: 200, data: crisisRequest() };
    });
    renderAt(`/requests/${REQUEST_ID}`);
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(where()).toBe(`/login?next=%2Frequests%2F${REQUEST_ID}`);

    await userEvent.type(screen.getByLabelText('Email'), 'dispatcher@samarthansathi.demo');
    await userEvent.type(screen.getByLabelText('Password'), 'demo-dispatcher-2026');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(where()).toBe(`/requests/${REQUEST_ID}`));
    expect(sent.find((s) => path(s) === 'POST /auth/login')?.body).toEqual({
        email: 'dispatcher@samarthansathi.demo',
        password: 'demo-dispatcher-2026', // pragma: allowlist secret
    });
});

test('a wrong password shows the server message and stays on the login page', async () => {
    serve(null, (s) => {
        if (path(s) === 'POST /auth/login')
            return { status: 401, data: { detail: 'Wrong email or password' } };
    });
    renderAt('/login');
    await userEvent.type(screen.getByLabelText('Email'), 'dispatcher@samarthansathi.demo');
    await userEvent.type(screen.getByLabelText('Password'), 'nope');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong email or password');
    expect(where()).toBe('/login');
});

test('a 204 from the refresh on load (no cookie) is signed out: the dashboard sends you to /login', async () => {
    const sent = serve(null, (s) => {
        if (path(s) === 'POST /auth/refresh') return { status: 204, data: '' };
    });
    renderAt('/dashboard');
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(where()).toBe('/login?next=%2Fdashboard');
    expect(sent.filter((s) => path(s) === 'POST /auth/refresh')).toHaveLength(1); // no retry
    expect(useSession.getState()).toMatchObject({ status: 'signedOut', user: null });
});

test.each(['/', '/report', '/login'])(
    '%s stays public: no redirect when signed out',
    async (at) => {
        serve(null);
        renderAt(at);
        await waitFor(() => expect(where()).toBe(at));
    },
);

test.each([
    ['/dashboard', '/dashboard'],
    ['//evil.example', '/dashboard'],
    ['https://evil.example', '/dashboard'],
    [null, '/dashboard'],
    ['/requests/1?x=1', '/requests/1?x=1'],
    // What a browser reads as another host (the security audit, 9A).
    ['/\\evil.example', '/dashboard'],
    ['/\\/evil.example', '/dashboard'],
    ['/\t/evil.example', '/dashboard'],
    ['/\n/evil.example', '/dashboard'],
    ['/.//evil.example', '/dashboard'],
    ['javascript:alert(1)', '/dashboard'],
    ['\\\\evil.example', '/dashboard'],
    // Encoded slashes stay a path on this site.
    ['/%2F%2Fevil.example', '/%2F%2Fevil.example'],
    // Hosts the URL parser rejects (it throws): back to the dashboard, never an error.
    ['//[', '/dashboard'],
    ['/\\[', '/dashboard'],
    ['//a b', '/dashboard'],
    ['//%zz', '/dashboard'],
    ['//evil:99999999', '/dashboard'],
    ['//:@', '/dashboard'],
])('the way back after login only leads into this site (%s)', (next, expected) => {
    expect(safeNext(next)).toBe(expected);
});

test('a next the URL parser rejects still shows the sign-in form', async () => {
    serve(null);
    renderAt('/login?next=//%5B');
    expect(await screen.findByLabelText('Email')).toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toBeInTheDocument();
});

// ----- the landing page's demo accounts -----

test('the landing page shows both demo accounts, and a button fills the sign-in form', async () => {
    serve(null);
    renderAt('/');
    for (const account of DEMO_ACCOUNTS) {
        expect(screen.getByText(account.email)).toBeInTheDocument();
        expect(screen.getByText(account.password)).toBeInTheDocument();
    }
    expect(screen.getByText(SESSION_NOTICE)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Use the admin account' }));
    expect(where()).toBe('/login');
    expect(screen.getByLabelText('Email')).toHaveValue('admin@samarthansathi.demo');
    expect(screen.getByLabelText('Password')).toHaveValue('demo-admin-2026');
    expect(screen.getByText(SESSION_NOTICE)).toBeInTheDocument(); // said on the login page too
});

// ----- roles -----

const screens = () =>
    within(screen.getByRole('navigation', { name: 'Screens' }))
        .getAllByRole('link')
        .map((l) => l.textContent);

test('the navigation of an admin adds Providers and the Audit log', async () => {
    serve('admin');
    renderAt(`/dashboard`);
    await screen.findByRole('button', { name: /Sign out/ });
    expect(screens()).toEqual(['Dashboard', 'Resources', 'Providers', 'Audit log']);
});

test('a dispatcher is offered only Dashboard and Resources, on every page', async () => {
    serve('dispatcher', (s) => {
        if (path(s) === `GET /requests/${REQUEST_ID}`)
            return { status: 200, data: crisisRequest() };
    });
    renderAt(`/requests/${REQUEST_ID}`);
    expect(await screen.findByRole('button', { name: /Sign out/ })).toBeInTheDocument();
    expect(screens()).toEqual(['Dashboard', 'Resources']);

    await userEvent.click(screen.getByRole('link', { name: 'Dashboard' }));
    expect(
        await screen.findByRole('heading', { name: 'Dispatcher dashboard' }),
    ).toBeInTheDocument();
    expect(screens()).toEqual(['Dashboard', 'Resources']);
});

test.each(['/admin/providers', '/admin/audit'])(
    'a dispatcher opening %s by URL sees the 403 page',
    async (url) => {
        serve('dispatcher');
        renderAt(url);
        expect(await screen.findByRole('heading', { name: 'Not allowed' })).toBeInTheDocument();
        expect(screen.getByText(/needs the admin role/)).toBeInTheDocument();
        expect(document.title).toBe('Not allowed · SamarthanSathi');
    },
);

test.each(['/admin', '/admin/resources'])(
    'an old link, %s, opens the resources for either role',
    async (url) => {
        serve('dispatcher');
        renderAt(url);
        await waitFor(() => expect(where()).toBe('/resources'));
        expect(await screen.findByRole('heading', { name: 'Resources' })).toBeInTheDocument();
    },
);

// ----- sign out -----

test('signing out calls logout and goes to /login; the dashboard then sends you there too', async () => {
    const sent = serve('dispatcher');
    renderAt('/dashboard');
    await userEvent.click(await screen.findByRole('button', { name: /Sign out/ }));
    await waitFor(() => expect(where()).toBe('/login'));
    const logout = sent.find((s) => path(s) === 'POST /auth/logout');
    expect(logout?.withCredentials).toBe(true);

    await userEvent.click(screen.getByRole('link', { name: 'SamarthanSathi' })); // the logo, home
    await userEvent.click(screen.getAllByRole('link', { name: 'Open the dashboard' })[0]);
    await waitFor(() => expect(where()).toBe('/login?next=%2Fdashboard'));
});
