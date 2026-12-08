import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import LandingPage from './LandingPage';

test('landing page links to the dashboard', () => {
    render(
        <MemoryRouter>
            <LandingPage />
        </MemoryRouter>,
    );
    expect(screen.getByRole('link', { name: 'Launch System' })).toHaveAttribute(
        'href',
        '/dashboard',
    );
});
