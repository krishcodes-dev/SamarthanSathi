import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import useStore from '../store/useStore';
import { match, queueItem, REQUEST_ID } from '../test/data';
import RequestCard from './RequestCard';

async function suggestedQuantity(requested: number | null, available: number): Promise<string> {
    useStore.setState({ resourceMatches: { [REQUEST_ID]: [match(available)] } });
    render(<RequestCard request={queueItem({ quantity: requested })} />);
    await userEvent.click(screen.getByRole('button', { name: /Find Resources/ }));
    await userEvent.click(screen.getByRole('button', { name: /Dispatch Resource/ }));
    return (screen.getByRole('spinbutton') as HTMLInputElement).value;
}

test.each([
    [3, 5, '3'], // the request's quantity
    [null, 5, '1'], // no quantity extracted: 1
    [10, 4, '4'], // never more than the resource has
])('requested %s with %s available suggests %s', async (requested, available, expected) => {
    expect(await suggestedQuantity(requested, available)).toBe(expected);
});
