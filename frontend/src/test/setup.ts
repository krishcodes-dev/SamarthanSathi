import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, beforeEach, vi } from 'vitest';
import { setAccessToken } from '../api/client';
import useSession from '../store/useSession';
import { fakeApi } from './fakeApi';
import { fakeStream } from './fakeStream';

// No test reaches the network: until a test installs its own, every call is faked, signed out.
beforeEach(() => {
    fakeApi((s) =>
        s.url.includes('/auth/')
            ? { status: 401, data: { detail: 'Not signed in' } }
            : { status: 200, data: {} },
    );
    fakeStream(); // the live stream: open, and silent unless a test drives it
});

afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    // Every test starts signed out, as a fresh page load does.
    setAccessToken(null);
    useSession.setState({ status: 'restoring', user: null });
});
