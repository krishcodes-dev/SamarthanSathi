import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { match, REQUEST_ID } from '../test/data';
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
