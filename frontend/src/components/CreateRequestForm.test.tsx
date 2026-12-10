import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, test, vi } from 'vitest';
import { apiClient, type PreviewResponse } from '../api/client';
import { resourceTypeValues } from '../api/schema';
import { fakeApi, type Sent } from '../test/fakeApi';
import { REQUEST_ID } from '../test/data';
import CreateRequestForm, { SLOW_SUBMIT_MS } from './CreateRequestForm';

const MESSAGE = 'Medical emergency at Bandra Station, need ambulance';
const PREVIEW: PreviewResponse = {
    preview_id: 'p1',
    raw_text: MESSAGE,
    flags: [],
    extraction: { need_type: 'medical', location: 'Bandra Station' },
    urgency_analysis: { score: 90, level: 'U1 - Critical', reasoning: [], confidence: 1 },
};

let sent: Sent[];
beforeEach(() => {
    sent = fakeApi((req) => {
        if (req.url.endsWith('/preview')) return { status: 200, data: PREVIEW };
        if (req.url.endsWith('/submit')) return { status: 201, data: { id: REQUEST_ID } };
        return { status: 201, data: { success: true } };
    });
});

const calls = () => sent.map((s) => [s.url.replace(/^.*\/api\/v1/, ''), s.body]);

async function preview() {
    const onSuccess = vi.fn();
    render(<CreateRequestForm onSuccess={onSuccess} />);
    await userEvent.type(screen.getByPlaceholderText(/Describe the crisis/), MESSAGE);
    await userEvent.click(screen.getByRole('button', { name: /Submit Report/ }));
    return onSuccess;
}

test('a correction is sent with submit, as the fields the reporter changed', async () => {
    const onSuccess = await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Incorrect/ }));
    await userEvent.selectOptions(screen.getByRole('combobox'), 'rescue');
    await userEvent.type(screen.getByPlaceholderText(/Andheri West/), '  Dadar Station ');
    await userEvent.click(screen.getByRole('button', { name: 'Submit Correction' }));

    expect(calls()).toEqual([
        ['/requests/preview', { raw_text: MESSAGE }],
        [
            '/requests/submit',
            { raw_text: MESSAGE, corrections: { need_type: 'rescue', location: 'Dadar Station' } },
        ],
    ]);
    expect(onSuccess).toHaveBeenCalledOnce();
});

test('only the corrected field is sent', async () => {
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Incorrect/ }));
    await userEvent.type(screen.getByPlaceholderText(/Andheri West/), 'Dadar Station');
    await userEvent.click(screen.getByRole('button', { name: 'Submit Correction' }));
    expect(calls()[1]).toEqual([
        '/requests/submit',
        { raw_text: MESSAGE, corrections: { location: 'Dadar Station' } },
    ]);
});

test('confirming sends no corrections and records the confirmation', async () => {
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    expect(calls()).toEqual([
        ['/requests/preview', { raw_text: MESSAGE }],
        ['/requests/submit', { raw_text: MESSAGE }],
        ['/feedback/user', { request_id: REQUEST_ID, is_correct: true }],
    ]);
});

test('need-type options are exactly the backend resource types', async () => {
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Incorrect/ }));
    const values = screen
        .getAllByRole('option')
        .map((o) => (o as HTMLOptionElement).value)
        .filter(Boolean);
    expect(values).toEqual([...resourceTypeValues]);
    expect(values).not.toContain('fire');
    expect(values).not.toContain('police');
});

test('a rejected preview shows the backend detail, joined reasons included', async () => {
    const detail = 'Invalid crisis message: Message too short; No crisis indicators found';
    fakeApi(() => ({ status: 400, data: { detail } }));
    await preview();
    expect(await screen.findByText(detail)).toBeInTheDocument();
});

test('a failed submit closes the dialog and shows the backend detail', async () => {
    const alert = vi.spyOn(window, 'alert').mockImplementation(() => {});
    fakeApi((req) =>
        req.url.endsWith('/preview')
            ? { status: 200, data: PREVIEW }
            : {
                  status: 422,
                  data: { detail: [{ msg: 'corrections must set need_type or location' }] },
              },
    );
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    expect(
        await screen.findByText('corrections must set need_type or location'),
    ).toBeInTheDocument();
    expect(screen.queryByText('Needs Confirmation')).not.toBeInTheDocument();
    expect(alert).not.toHaveBeenCalled();
});

test('the button spinner is a small icon in the button colour, with no "Loading..." text', async () => {
    apiClient.defaults.adapter = () => new Promise(() => {}); // the preview never answers
    render(<CreateRequestForm />);
    await userEvent.type(screen.getByPlaceholderText(/Describe the crisis/), MESSAGE);
    await userEvent.click(screen.getByRole('button', { name: /Submit Report/ }));
    const button = screen.getByRole('button', { name: /Analyzing/ });
    expect(button.querySelector('svg.animate-spin')).not.toBeNull();
    expect(button).not.toHaveTextContent('Loading...');
});

test('a slow submit says it can take up to a minute after the server has been idle', async () => {
    fakeApi(() => new Promise(() => {})); // the server is still waking
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
        await preview();
        expect(screen.queryByText(/up to a minute/)).not.toBeInTheDocument();
        await act(() => vi.advanceTimersByTimeAsync(SLOW_SUBMIT_MS));
        expect(
            screen.getByText(/up to a minute after the server has been idle/),
        ).toBeInTheDocument();
    } finally {
        vi.useRealTimers();
    }
});
