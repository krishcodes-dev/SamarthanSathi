import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { fakeApi, type Sent } from '../test/fakeApi';
import { dispatched, match, REQUEST_ID, RESOURCE_ID } from '../test/data';
import DispatchButton from './DispatchButton';
import ResourceMatchCard from './ResourceMatchCard';

// The Units field starts at the request's remaining need (from the matches response), or 1 when
// it is unknown, but never more than the resource has.
async function suggestedQuantity(remaining: number | null, available: number): Promise<string> {
    render(
        <ResourceMatchCard
            match={match(available)}
            requestId={REQUEST_ID}
            remainingQuantity={remaining}
        />,
    );
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    return (screen.getByRole('spinbutton') as HTMLInputElement).value;
}

test.each([
    [3, 5, '3'], // the remaining need
    [null, 5, '1'], // no quantity known: 1
    [10, 4, '4'], // never more than the resource has
])('remaining %s with %s available suggests %s', async (remaining, available, expected) => {
    expect(await suggestedQuantity(remaining, available)).toBe(expected);
});

// ----- Phase 9C: the confirmation, one submit, a 409 -----

function renderButton(props: Partial<Parameters<typeof DispatchButton>[0]> = {}) {
    render(
        <DispatchButton
            requestId={REQUEST_ID}
            resourceId={RESOURCE_ID}
            requestLabel="K7M2-9QXA (medical)"
            resourceName="Lilavati Hospital"
            suggestedQuantity={3}
            maxQuantity={5}
            {...props}
        />,
    );
}
const dispatchPosts = (sent: Sent[]) => sent.filter((s) => s.url.includes('/dispatch/'));

test('the confirmation names the request, the resource, the units and the stock left', async () => {
    renderButton();
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    // The whole sentence, across its bold parts.
    const sentence = () =>
        screen.getByText((_, el) => el?.tagName === 'P' && /^Send /.test(el.textContent ?? ''));
    expect(sentence()).toHaveTextContent(
        'Send 3 units from Lilavati Hospital to request K7M2-9QXA (medical). 2 of 5 would be left in stock.',
    );
    await userEvent.clear(screen.getByRole('spinbutton'));
    await userEvent.type(screen.getByRole('spinbutton'), '5');
    expect(sentence()).toHaveTextContent('Send 5 units from Lilavati Hospital');
    expect(sentence()).toHaveTextContent('0 of 5 would be left in stock.');
});

test('one submit only: the button is disabled while the dispatch is pending', async () => {
    let answer!: () => void;
    const sent = fakeApi((req: Sent) =>
        req.url.includes('/dispatch/')
            ? new Promise((resolve) => {
                  answer = () => resolve({ status: 201, data: dispatched(3) });
              })
            : { status: 200, data: {} },
    );
    const onSuccess = vi.fn();
    renderButton({ onSuccess });
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    const send = screen.getByRole('button', { name: /^Dispatch$/ });
    await userEvent.click(send);
    await userEvent.click(screen.getByRole('button', { name: /Dispatching/ }));
    expect(screen.getByRole('button', { name: /Dispatching/ })).toBeDisabled();
    expect(dispatchPosts(sent)).toHaveLength(1);
    answer();
    await waitFor(() => expect(onSuccess).toHaveBeenCalledOnce());
    expect(dispatchPosts(sent)).toHaveLength(1);
});

test('a 409 refetches the numbers and asks again, clamped to the new stock', async () => {
    let refused = true;
    const sent = fakeApi((req: Sent) => {
        if (!req.url.includes('/dispatch/')) return { status: 200, data: {} };
        if (refused) {
            refused = false;
            return { status: 409, data: { detail: 'Only 2 units left' } };
        }
        return { status: 201, data: dispatched(2) };
    });
    const onConflict = vi.fn();
    const onSuccess = vi.fn();
    const { rerender } = render(
        <DispatchButton
            requestId={REQUEST_ID}
            resourceId={RESOURCE_ID}
            resourceName="Lilavati Hospital"
            suggestedQuantity={3}
            maxQuantity={5}
            onConflict={onConflict}
            onSuccess={onSuccess}
        />,
    );
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
        /Only 2 units left The stock or the need changed meanwhile/,
    );
    expect(onConflict).toHaveBeenCalledOnce();
    expect(onSuccess).not.toHaveBeenCalled();

    // The refetch brought the new stock: the same form, asking again with it.
    rerender(
        <DispatchButton
            requestId={REQUEST_ID}
            resourceId={RESOURCE_ID}
            resourceName="Lilavati Hospital"
            suggestedQuantity={3}
            maxQuantity={2}
            onConflict={onConflict}
            onSuccess={onSuccess}
        />,
    );
    expect(screen.getByRole('spinbutton')).toHaveValue(2);
    expect(screen.getByText(/0 of 2 would be left in stock/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    await waitFor(() => expect(onSuccess).toHaveBeenCalledOnce());
    expect(dispatchPosts(sent).map((s) => s.params)).toEqual([{ quantity: 3 }, { quantity: 2 }]);
});

// Not the number field: on a phone that opens the keyboard over the Dispatch button.
test('opening the form focuses its sentence, Tab reaches Units, Cancel returns to Dispatch', async () => {
    renderButton();
    await userEvent.click(screen.getByRole('button', { name: /^Dispatch$/ }));
    const sentence = screen.getByText(/^Send/);
    expect(sentence).toHaveFocus();
    expect(sentence).toHaveAttribute('tabindex', '-1');
    await userEvent.tab();
    expect(screen.getByRole('spinbutton', { name: 'Units' })).toHaveFocus();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.getByRole('button', { name: /^Dispatch$/ })).toHaveFocus();
});
