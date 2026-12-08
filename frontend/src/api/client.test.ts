import { beforeEach, expect, test, vi } from 'vitest';
import api from './client';
import { fakeApi } from '../test/fakeApi';

beforeEach(() => {
    vi.spyOn(console, 'log').mockImplementation(() => {});
    vi.spyOn(console, 'error').mockImplementation(() => {});
});

test.each([
    [
        400,
        { detail: 'Invalid crisis message: Too short; Looks like spam' },
        'Invalid crisis message: Too short; Looks like spam',
    ],
    [404, { detail: 'Resource 1 not found' }, 'Resource 1 not found'],
    [
        409,
        { detail: 'Resource 1 has fewer than 5 units available' },
        'Resource 1 has fewer than 5 units available',
    ],
    [
        422,
        { detail: [{ msg: 'Input should be greater than 0' }, { msg: 'Field required' }] },
        'Input should be greater than 0; Field required',
    ],
    [500, { detail: 'Internal server error' }, 'Internal server error'],
    [502, 'Bad gateway', 'Server error (502)'],
])('a %s rejects with the backend detail as the message', async (status, data, message) => {
    fakeApi(() => ({ status, data }));
    await expect(api.getQueue()).rejects.toThrow(new Error(message));
});

test('the health check calls /health at the server root', async () => {
    const sent = fakeApi(() => ({ status: 200, data: { status: 'healthy' } }));
    await api.healthCheck();
    expect(sent.map((s) => [s.method, s.url])).toEqual([['GET', 'http://localhost:8000/health']]);
});
