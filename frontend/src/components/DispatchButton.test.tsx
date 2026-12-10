import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import useStore from '../store/useStore';
import { match, matches, queueItem, REQUEST_ID } from '../test/data';
import RequestCard from './RequestCard';

async function suggestedQuantity(remaining: number | null, available: number): Promise<string> {
    // The matches response carries the remaining need; the queue item's own quantity is stale on
    // purpose here, to show the field follows the API's remaining need.
    useStore.setState({
        resourceMatches: { [REQUEST_ID]: matches([match(available)], remaining) },
    });
    render(
        <MemoryRouter>
            <RequestCard request={queueItem({ quantity: 50 })} />
        </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole('button', { name: /Find Resources/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));
    return (screen.getByRole('spinbutton') as HTMLInputElement).value;
}

test.each([
    [3, 5, '3'], // the remaining need
    [null, 5, '1'], // no quantity known: 1
    [10, 4, '4'], // never more than the resource has
])('remaining %s with %s available suggests %s', async (remaining, available, expected) => {
    expect(await suggestedQuantity(remaining, available)).toBe(expected);
});
