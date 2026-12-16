import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, test, vi } from 'vitest';
import type { RequestStatus, StatusLookup } from '../api/client';
import { fakeApi } from '../test/fakeApi';
import { leaveAndReturn, REFERENCE_CODE } from '../test/data';
import StatusPage from './StatusPage';

const NOT_FOUND = 'No report has this code. Check it and try again.';
// The page shows the API's words (reporter_messages.py), whatever they are: these stand in.
const sentence = (status: RequestStatus) => `The API's sentence for ${status}.`;
const MERGED_NOTE = "The API's note for a merged report.";

function lookup(overrides: Partial<StatusLookup> = {}): StatusLookup {
    return {
        code: REFERENCE_CODE,
        status: 'new',
        status_changed_at: new Date(Date.now() - 5 * 60_000).toISOString(),
        merged: false,
        sentence: sentence(overrides.status ?? 'new'),
        merged_note: null,
        ...overrides,
    };
}

function renderAt(path: string) {
    render(
        <MemoryRouter initialEntries={[path]}>
            <Routes>
                <Route path="/status" element={<StatusPage />} />
                <Route path="/status/:code" element={<StatusPage />} />
            </Routes>
        </MemoryRouter>,
    );
}

const SHOWN: RequestStatus[] = ['new', 'in_progress', 'fulfilled', 'closed', 'cancelled'];

test.each(SHOWN)('a %s report gets its one plain sentence and when it changed', async (status) => {
    const sent = fakeApi(() => ({ status: 200, data: lookup({ status }) }));
    renderAt(`/status/${REFERENCE_CODE}`);
    expect(await screen.findByText(sentence(status))).toBeInTheDocument();
    expect(screen.getByText('5 min ago')).toBeInTheDocument();
    expect(screen.getByText(REFERENCE_CODE)).toBeInTheDocument();
    expect(sent.map((s) => s.url.replace(/^.*\/api\/v1/, ''))).toEqual([
        `/status/${REFERENCE_CODE}`,
    ]);
    expect(sent[0].auth).toBeUndefined(); // public: no account needed
});

test('the page keeps no sentences of its own: they come from the API', async () => {
    fakeApi(() => ({
        status: 200,
        data: lookup({ status: 'in_progress', sentence: 'Help is on the way.' }),
    }));
    renderAt(`/status/${REFERENCE_CODE}`);
    expect(await screen.findByText('Help is on the way.')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Help is on the way.');
});

test('a merged report says so, then where the other report stands', async () => {
    fakeApi(() => ({
        status: 200,
        data: lookup({ status: 'in_progress', merged: true, merged_note: MERGED_NOTE }),
    }));
    renderAt(`/status/${REFERENCE_CODE}`);
    expect(await screen.findByText(MERGED_NOTE)).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent(sentence('in_progress'));
});

test('an unknown code shows the server’s message', async () => {
    fakeApi(() => ({ status: 404, data: { detail: NOT_FOUND } }));
    renderAt('/status/ZZZZ-ZZZZ');
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_FOUND);
});

test('Refresh asks again and shows the new status', async () => {
    let status: RequestStatus = 'new';
    const sent = fakeApi(() => ({ status: 200, data: lookup({ status }) }));
    renderAt(`/status/${REFERENCE_CODE}`);
    await screen.findByText(sentence('new'));
    status = 'in_progress';
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByText(sentence('in_progress'))).toBeInTheDocument();
    expect(sent).toHaveLength(2);
});

test('coming back to the tab refetches; there is no timer', async () => {
    let status: RequestStatus = 'new';
    const sent = fakeApi(() => ({ status: 200, data: lookup({ status }) }));
    renderAt(`/status/${REFERENCE_CODE}`);
    await screen.findByText(sentence('new'));
    status = 'fulfilled';
    leaveAndReturn();
    expect(await screen.findByText(sentence('fulfilled'))).toBeInTheDocument();
    expect(sent).toHaveLength(2);
});

test('/status takes a code and opens its page', async () => {
    const sent = fakeApi(() => ({ status: 200, data: lookup() }));
    renderAt('/status');
    expect(sent).toHaveLength(0);
    await userEvent.type(screen.getByLabelText('Reference code'), ' k7m2-9qxa ');
    await userEvent.click(screen.getByRole('button', { name: /Check/ }));
    expect(await screen.findByText(sentence('new'))).toBeInTheDocument();
    // The server reads any case; the page sends what was typed.
    expect(sent[0].url).toMatch(/\/status\/k7m2-9qxa$/);
});

test('the answer says when it was checked, and nothing polls in the meantime', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
        vi.setSystemTime(new Date(2026, 11, 15, 14, 5));
        const sent = fakeApi(() => ({ status: 200, data: lookup() }));
        renderAt(`/status/${REFERENCE_CODE}`);
        expect(await screen.findByText('Checked at 14:05')).toBeInTheDocument();
        await act(() => vi.advanceTimersByTimeAsync(10 * 60_000)); // ten idle minutes
        expect(sent).toHaveLength(1);
        expect(screen.getByText('Checked at 14:05')).toBeInTheDocument();
    } finally {
        vi.useRealTimers();
    }
});

test('the code field shows its placeholder in the body font, as Find by code does', () => {
    renderAt('/status');
    const field = screen.getByLabelText('Reference code');
    expect(field).toHaveClass('font-mono', 'placeholder:font-sans', 'placeholder:normal-case');
});
