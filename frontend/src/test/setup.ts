import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, beforeEach, vi } from 'vitest';
import { setAccessToken } from '../api/client';
import useSession from '../store/useSession';
import { fakeApi } from './fakeApi';

// No test reaches the network: until a test installs its own, every call is faked, signed out.
beforeEach(() => {
    fakeApi((s) =>
        s.url.includes('/auth/')
            ? { status: 401, data: { detail: 'Not signed in' } }
            : { status: 200, data: {} },
    );
});

afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    // Every test starts signed out, as a fresh page load does.
    setAccessToken(null);
    useSession.setState({ status: 'restoring', user: null });
});
