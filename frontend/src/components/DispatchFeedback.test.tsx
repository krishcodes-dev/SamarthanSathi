import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import api from '../api/client';
import { fakeApi } from '../test/fakeApi';
import DispatchFeedback from './DispatchFeedback';

const REQUEST_ID = '11111111-1111-1111-1111-111111111111';

test('the client posts dispatcher feedback to /feedback/dispatcher', async () => {
    const sent = fakeApi(() => ({ status: 201, data: { success: true } }));
    await api.submitDispatcherFeedback({ request_id: REQUEST_ID, matching_rating: 4 });
    expect(sent).toEqual([
        {
            method: 'POST',
            url: 'http://localhost:8000/api/v1/feedback/dispatcher',
            params: undefined,
            body: { request_id: REQUEST_ID, matching_rating: 4 },
        },
    ]);
});

test('submitting the form sends the ratings and comment for this request', async () => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    const sent = fakeApi(() => ({ status: 201, data: { success: true } }));
    const onComplete = vi.fn();
    render(<DispatchFeedback requestId={REQUEST_ID} onComplete={onComplete} />);
    await userEvent.click(screen.getAllByTitle('Rate extraction quality')[4]);
    await userEvent.click(screen.getAllByTitle('Rate matching quality')[2]);
    await userEvent.type(screen.getByPlaceholderText(/Optional comments/), 'good match');
    await userEvent.click(screen.getByRole('button', { name: 'Submit Feedback' }));
    expect(sent.map((s) => [s.method, s.url, s.body])).toEqual([
        [
            'POST',
            'http://localhost:8000/api/v1/feedback/dispatcher',
            {
                request_id: REQUEST_ID,
                extraction_rating: 5,
                matching_rating: 3,
                comment: 'good match',
            },
        ],
    ]);
    expect(onComplete).toHaveBeenCalledOnce();
});
