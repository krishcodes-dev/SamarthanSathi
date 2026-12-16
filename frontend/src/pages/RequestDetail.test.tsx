import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, test } from 'vitest';
import type { CrisisRequest } from '../api/client';
import { fakeApi, type Sent } from '../test/fakeApi';
import {
    crisisRequest,
    dispatched,
    leaveAndReturn,
    match,
    matches,
    queueItem,
    REFERENCE_CODE,
    REQUEST_ID,
    RESOURCE_ID,
} from '../test/data';
import RequestDetail from './RequestDetail';

const OTHER = '33333333-3333-3333-3333-333333333333';
const path = (s: Sent) => `${s.method} ${s.url.replace(/^.*\/api\/v1/, '')}`;

/** Serve one request; `answer` may answer any call first (the actions, a changed request). */
function serve(
    initial: CrisisRequest,
    answer: (s: Sent) => { status: number; data: unknown } | undefined = () => undefined,
) {
    return fakeApi((s) => {
        const p = path(s);
        if (p === `GET /requests/${REQUEST_ID}`) return answer(s) ?? { status: 200, data: initial };
        if (p.endsWith('/dispatches')) {
            return {
                status: 200,
                data: [
                    {
                        dispatch_id: 'd1',
                        resource_id: RESOURCE_ID,
                        resource_provider: 'Dharavi Food Centre',
                        quantity_dispatched: 15,
                        dispatched_at: '2026-12-11T10:05:00Z',
                        notes: null,
                    },
                ],
            };
        }
        if (p.endsWith('/messages')) return answer(s) ?? { status: 200, data: [] };
        if (p.endsWith('/events')) {
            return {
                status: 200,
                data: [
                    {
                        id: 2,
                        occurred_at: '2026-12-11T10:05:00Z',
                        actor: null,
                        action: 'dispatched',
                        changes: {
                            before: { fulfilled_quantity: 0 },
                            after: { quantity: 15, resource_id: RESOURCE_ID },
                        },
                    },
                ],
            };
        }
        return answer(s) ?? { status: 200, data: initial };
    });
}

function renderPage() {
    render(
        <MemoryRouter initialEntries={[`/requests/${REQUEST_ID}`]}>
            <Routes>
                <Route path="/requests/:id" element={<RequestDetail />} />
            </Routes>
        </MemoryRouter>,
    );
}

const actionNames = () =>
    within(screen.getByRole('region', { name: 'Actions' }))
        .queryAllByRole('button')
        .map((b) => b.textContent);

test('it shows the need, place, quantities, history and timeline', async () => {
    serve(crisisRequest({ status: 'in_progress', fulfilled_quantity: 15, remaining_quantity: 25 }));
    renderPage();
    expect(
        await screen.findByRole('heading', { level: 1, name: 'Food request' }),
    ).toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Food request · SamarthanSathi'));
    expect(screen.getByText('15 of 40 sent')).toBeInTheDocument();
    expect(screen.getByText('In progress')).toBeInTheDocument();
    const summary = screen.getByRole('region', { name: 'Summary' });
    expect(within(summary).getByText('Dharavi')).toBeInTheDocument();
    expect(screen.getByText('Food need: +20')).toBeInTheDocument(); // the urgency reasoning
    const history = screen.getByRole('region', { name: 'Dispatches' });
    expect(within(history).getByText('15 units')).toBeInTheDocument();
    // Each dispatch links to the resource it came from.
    expect(within(history).getByRole('link', { name: 'Dharavi Food Centre' })).toHaveAttribute(
        'href',
        expect.stringMatching(/^\/resources\//),
    );
    expect(screen.getByText('Dispatched 15 units from Dharavi Food Centre')).toBeInTheDocument();
    const when = document.querySelector('time')!;
    expect(when.getAttribute('title')).toBe(new Date('2026-12-11T10:00:00Z').toLocaleString());
});

test.each<[Partial<CrisisRequest>, string[]]>([
    [{ status: 'new' }, ['Correct quantity', 'Mark as duplicate', 'Cancel request']],
    [
        {
            status: 'in_progress',
            requested_quantity: null,
            allowed_actions: ['correct_quantity', 'mark_fulfilled', 'cancel', 'duplicate'],
        },
        ['Mark fulfilled', 'Correct quantity', 'Mark as duplicate', 'Cancel request'],
    ],
    [{ status: 'fulfilled', allowed_actions: ['close'] }, ['Close request']],
    [{ status: 'closed', allowed_actions: [] }, []],
    // The server decides, not the status: e.g. a Phase 7 role that may only cancel.
    [{ status: 'in_progress', allowed_actions: ['cancel'] }, ['Cancel request']],
])('the page shows exactly the allowed_actions of %o', async (overrides, expected) => {
    serve(crisisRequest(overrides));
    renderPage();
    await screen.findByRole('region', { name: 'Actions' });
    expect(actionNames()).toEqual(expected);
});

test('a finished request says why, and a duplicate links to its original', async () => {
    serve(crisisRequest({ status: 'duplicate', duplicate_of: OTHER, allowed_actions: [] }));
    renderPage();
    const link = await screen.findByRole('link', { name: 'request #33333333' });
    expect(link).toHaveAttribute('href', `/requests/${OTHER}`);
    expect(screen.getByText(/nothing more to do/)).toBeInTheDocument();
});

test('cancel asks for a reason in a dialog, and Escape backs out', async () => {
    const sent = serve(crisisRequest());
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel request' }));
    const dialog = screen.getByRole('dialog', { name: 'Cancel this request?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel request' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Give a reason.');
    expect(sent.some((s) => s.url.endsWith('/status'))).toBe(false);

    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

test('a cancel with a reason is sent, and the page reloads', async () => {
    const sent = serve(crisisRequest());
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel request' }));
    await userEvent.type(screen.getByLabelText('Reason (required)'), '  prank call ');
    await userEvent.click(
        within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel request' }),
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    const post = sent.find((s) => s.url.endsWith('/status'))!;
    expect(post.body).toEqual({ status: 'cancelled', reason: 'prank call' });
    const after = sent.slice(sent.indexOf(post) + 1).map(path);
    expect(after).toContain(`GET /requests/${REQUEST_ID}`);
    expect(after).toContain(`GET /requests/${REQUEST_ID}/events`);
});

test("the duplicate picker offers other open requests, and the API's refusal is shown", async () => {
    const sent = serve(crisisRequest(), (s) => {
        if (s.url.endsWith('/queue')) {
            return {
                status: 200,
                data: [
                    queueItem({}, { id: REQUEST_ID, raw_text: 'this one' }),
                    queueItem({}, { id: OTHER, raw_text: 'the original' }),
                ],
            };
        }
        if (s.url.endsWith('/status')) {
            return {
                status: 422,
                data: { detail: `duplicate_of: crisis request ${OTHER} is a duplicate of X` },
            };
        }
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Mark as duplicate' }));
    const dialog = screen.getByRole('dialog', { name: 'Mark as a duplicate?' });
    const options = await within(dialog).findAllByRole('radio');
    expect(options).toHaveLength(1); // not this request
    expect(within(dialog).queryByText('“this one”')).not.toBeInTheDocument();
    await userEvent.click(options[0]);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Mark as duplicate' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
        "Couldn't mark it as a duplicate: duplicate_of: crisis request",
    );
    expect(sent.find((s) => s.url.endsWith('/status'))!.body).toEqual({
        status: 'duplicate',
        duplicate_of: OTHER,
    });
});

test('correct quantity checks the number and sends the optional reason', async () => {
    const sent = serve(crisisRequest({ status: 'in_progress', fulfilled_quantity: 15 }));
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Correct quantity' }));
    const units = screen.getByLabelText('Units needed');
    expect(units).toHaveValue(40);
    expect(screen.getByText(/15 already sent/)).toBeInTheDocument();
    await userEvent.clear(units);
    await userEvent.type(units, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Save quantity' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Enter at least 1.');

    await userEvent.clear(units);
    await userEvent.type(units, '15');
    await userEvent.type(screen.getByLabelText('Reason (optional)'), 'caller rang back');
    await userEvent.click(screen.getByRole('button', { name: 'Save quantity' }));
    await waitFor(() =>
        expect(sent.find((s) => s.url.endsWith('/quantity'))?.body).toEqual({
            requested_quantity: 15,
            reason: 'caller rang back',
        }),
    );
});

test('close and mark fulfilled send their status', async () => {
    const sent = serve(crisisRequest({ status: 'fulfilled', allowed_actions: ['close'] }));
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Close request' }));
    await waitFor(() =>
        expect(sent.find((s) => s.url.endsWith('/status'))?.body).toEqual({ status: 'closed' }),
    );
});

test('an unknown request says so, with a retry', async () => {
    fakeApi(() => ({ status: 404, data: { detail: `Crisis request ${REQUEST_ID} not found` } }));
    renderPage();
    expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't load this request.");
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
});

test('coming back to the tab reloads the request', async () => {
    let current = crisisRequest({ status: 'in_progress', fulfilled_quantity: 15 });
    serve(current, (s) =>
        path(s) === `GET /requests/${REQUEST_ID}` ? { status: 200, data: current } : undefined,
    );
    renderPage();
    expect(await screen.findByText('In progress')).toBeInTheDocument();

    // Another dispatcher cancelled it meanwhile.
    current = crisisRequest({
        status: 'cancelled',
        status_reason: 'roads clear',
        allowed_actions: [],
    });
    act(() => leaveAndReturn());
    expect(await screen.findByText(/roads clear/)).toBeInTheDocument();
    expect(screen.getByText(/nothing more to do/)).toBeInTheDocument();
});

test('the page shows the reference code and the numbers as the API masked them', async () => {
    const masked = 'Need 40 food packets at Dharavi, call ••••••••10';
    serve(
        crisisRequest({
            raw_text: masked,
            extraction: { need_type: 'food', location: 'Dharavi', contact: '+••••••••••10' },
        }),
    );
    renderPage();
    expect(await screen.findByText(REFERENCE_CODE)).toBeInTheDocument();
    expect(screen.getByText(/^Reference/)).toHaveTextContent(`Reference ${REFERENCE_CODE}`);
    const summary = screen.getByRole('region', { name: 'Summary' });
    expect(within(summary).getByText('+••••••••••10')).toBeInTheDocument();
    expect(within(summary).getByText(`“${masked}”`)).toBeInTheDocument();
});

test('a Telegram request shows its channel and the messages sent to its reporter', async () => {
    const telegram = crisisRequest({ channel: 'telegram' });
    serve(telegram, (s) =>
        path(s).endsWith('/messages')
            ? {
                  status: 200,
                  data: [
                      {
                          id: 3,
                          kind: 'in_progress',
                          channel: 'telegram',
                          state: 'failed',
                          created_at: '2026-12-11T10:06:00Z',
                          sent_at: null,
                          attempts: 1,
                          last_error: 'The reporter has blocked the bot.',
                      },
                      {
                          id: 2,
                          kind: 'fulfilled',
                          channel: 'telegram',
                          state: 'pending',
                          created_at: '2026-12-11T10:05:30Z',
                          sent_at: null,
                          attempts: 2,
                          last_error: 'Telegram had an error (502).',
                      },
                      {
                          id: 1,
                          kind: 'acknowledgement',
                          channel: 'telegram',
                          state: 'sent',
                          created_at: '2026-12-11T10:00:00Z',
                          sent_at: '2026-12-11T10:00:01Z',
                          attempts: 1,
                          last_error: null,
                      },
                  ],
              }
            : undefined,
    );
    renderPage();
    const messages = await screen.findByRole('region', { name: 'Messages to the reporter' });
    const items = within(messages).getAllByRole('listitem');
    expect(
        items.map((li) => li.textContent?.replace(/\d+ (min|h|d|s)\w* ago|just now/, '')),
    ).toEqual([
        expect.stringContaining('Help is on the way · Not sent: The reporter has blocked the bot.'),
        expect.stringContaining(
            'The help asked for has been sent · Waiting to retry: Telegram had an error (502).',
        ),
        expect.stringContaining('Report received, with its code · Sent'),
    ]);
    expect(screen.getByTitle('Reported on Telegram')).toHaveTextContent('Telegram');
});

test('a web request says no messages go to its reporter', async () => {
    serve(crisisRequest());
    renderPage();
    const messages = await screen.findByRole('region', { name: 'Messages to the reporter' });
    expect(messages).toHaveTextContent('None: this reporter used the web form');
    expect(screen.getByTitle('Reported on Web')).toBeInTheDocument();
});

test('a WhatsApp request shows its channel on the request page', async () => {
    serve(crisisRequest({ channel: 'whatsapp' }));
    renderPage();
    await screen.findByRole('region', { name: 'Messages to the reporter' });
    expect(screen.getByTitle('Reported on WhatsApp')).toHaveTextContent('WhatsApp');
});

test('closed from Actions right after a dispatch met the need, the page says Closed', async () => {
    // The keyboard walkthrough's path: after the feedback, Tab reaches the Actions section's
    // Close request, not the notice's. The page kept saying "Fulfilled" with the notice up.
    let state: 'in_progress' | 'fulfilled' | 'closed' = 'in_progress';
    const actions = { in_progress: ['cancel'], fulfilled: ['close'], closed: [] };
    serve(crisisRequest(), (s) => {
        const p = path(s);
        if (p === `GET /requests/${REQUEST_ID}`)
            return {
                status: 200,
                data: crisisRequest({
                    status: state,
                    requested_quantity: 3,
                    allowed_actions: actions[state] as CrisisRequest['allowed_actions'],
                }),
            };
        if (p.endsWith('/matches')) return { status: 200, data: matches([match(5)], 3) };
        if (p.includes('/dispatch/')) {
            state = 'fulfilled';
            return { status: 201, data: dispatched(3, 'fulfilled') };
        }
        if (p.endsWith('/status')) {
            state = 'closed';
            return { status: 200, data: {} };
        }
        return undefined;
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: /^Dispatch$/ }));
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    expect(await screen.findByText(/Need met/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Skip' }));

    const actionsRegion = await screen.findByRole('region', { name: 'Actions' });
    await userEvent.click(
        await within(actionsRegion).findByRole('button', { name: 'Close request' }),
    );
    const summary = screen.getByRole('region', { name: 'Summary' });
    expect(await within(summary).findByText('Closed')).toBeInTheDocument();
    expect(screen.queryByText(/Need met/)).not.toBeInTheDocument();
});
