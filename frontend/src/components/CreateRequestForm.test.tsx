import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, test, vi } from 'vitest';
import { apiClient, type PreviewResponse } from '../api/client';
import { resourceTypeValues } from '../api/schema';
import { fakeApi, type Sent } from '../test/fakeApi';
import { REFERENCE_CODE, REQUEST_ID } from '../test/data';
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
        if (req.url.endsWith('/submit'))
            return { status: 201, data: { id: REQUEST_ID, reference_code: REFERENCE_CODE } };
        return { status: 201, data: { success: true } };
    });
});

const ID = expect.stringMatching(/^[0-9a-f-]{36}$/);
const calls = () => sent.map((s) => [s.url.replace(/^.*\/api\/v1/, ''), s.body]);
const submits = () => sent.filter((s) => s.url.endsWith('/submit'));
const sentId = (i: number) =>
    (submits()[i].body as { client_message_id: string }).client_message_id;

function renderForm(onSuccess = vi.fn()) {
    render(
        <MemoryRouter>
            <CreateRequestForm onSuccess={onSuccess} />
        </MemoryRouter>,
    );
    return onSuccess;
}

async function preview() {
    const onSuccess = renderForm();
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
            {
                raw_text: MESSAGE,
                corrections: { need_type: 'rescue', location: 'Dadar Station' },
                client_message_id: ID,
            },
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
        { raw_text: MESSAGE, corrections: { location: 'Dadar Station' }, client_message_id: ID },
    ]);
});

test('confirming sends no corrections and records the confirmation', async () => {
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    expect(calls()).toEqual([
        ['/requests/preview', { raw_text: MESSAGE }],
        ['/requests/submit', { raw_text: MESSAGE, client_message_id: ID }],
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
    renderForm();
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

// ----- Phase 8A: the code, and one id per message -----

test('once sent, the form shows the code, what happens next and a link to its status', async () => {
    const onSuccess = await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    expect(await screen.findByTestId('reference-code')).toHaveTextContent(REFERENCE_CODE);
    expect(screen.getByText(/A dispatcher sees it in their queue/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Check its status' })).toHaveAttribute(
        'href',
        `/status/${REFERENCE_CODE}`,
    );
    expect(onSuccess).toHaveBeenCalledWith(expect.objectContaining({ id: REQUEST_ID }));
});

test('the copy button copies the code', async () => {
    const user = userEvent.setup();
    await previewWith(user);
    await user.click(await screen.findByRole('button', { name: /Correct$/ }));
    await user.click(await screen.findByRole('button', { name: 'Copy code' }));
    expect(await navigator.clipboard.readText()).toBe(REFERENCE_CODE);
    expect(screen.getByRole('button', { name: 'Copied' })).toBeInTheDocument();
});

async function previewWith(user: ReturnType<typeof userEvent.setup>) {
    renderForm();
    await user.type(screen.getByPlaceholderText(/Describe the crisis/), MESSAGE);
    await user.click(screen.getByRole('button', { name: /Submit Report/ }));
}

/** The first submit times out (the server is waking), every later one succeeds. */
function timeoutOnce() {
    let submits = 0;
    return fakeApi((req) => {
        if (req.url.endsWith('/preview')) return { status: 200, data: PREVIEW };
        if (req.url.endsWith('/submit') && submits++ === 0)
            return { status: 504, data: { detail: 'Request timeout - server is slow' } };
        if (req.url.endsWith('/submit'))
            return { status: 200, data: { id: REQUEST_ID, reference_code: REFERENCE_CODE } };
        return { status: 201, data: { success: true } };
    });
}

async function confirmAgain() {
    await userEvent.click(screen.getByRole('button', { name: /Submit Report/ }));
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
}

test('a retry after a timeout sends the same message id', async () => {
    sent = timeoutOnce();
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    expect(await screen.findByText('Request timeout - server is slow')).toBeInTheDocument();
    await confirmAgain();
    expect(await screen.findByTestId('reference-code')).toHaveTextContent(REFERENCE_CODE);
    expect(submits()).toHaveLength(2);
    expect(sentId(1)).toBe(sentId(0));
});

test('a changed text after a failure gets a new message id', async () => {
    sent = timeoutOnce();
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    await screen.findByText('Request timeout - server is slow');
    await userEvent.type(screen.getByPlaceholderText(/Describe the crisis/), ' urgently');
    await confirmAgain();
    await screen.findByTestId('reference-code');
    expect(sentId(1)).not.toBe(sentId(0));
});

test('changed corrections after a failure get a new message id', async () => {
    sent = timeoutOnce();
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    await screen.findByText('Request timeout - server is slow');
    await userEvent.click(screen.getByRole('button', { name: /Submit Report/ }));
    await userEvent.click(await screen.findByRole('button', { name: /Incorrect/ }));
    await userEvent.selectOptions(screen.getByRole('combobox'), 'rescue');
    await userEvent.click(screen.getByRole('button', { name: 'Submit Correction' }));
    await screen.findByTestId('reference-code');
    expect(sentId(1)).not.toBe(sentId(0));
});

test('the next report after a sent one gets a new message id', async () => {
    await preview();
    await userEvent.click(await screen.findByRole('button', { name: /Correct$/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Send another report' }));
    await userEvent.type(screen.getByPlaceholderText(/Describe the crisis/), MESSAGE);
    await confirmAgain();
    await screen.findByTestId('reference-code');
    expect(sentId(1)).not.toBe(sentId(0));
});
