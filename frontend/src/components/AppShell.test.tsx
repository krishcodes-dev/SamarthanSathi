import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test } from 'vitest';
import { signInAs } from '../test/data';
import AppShell, { ADMIN_NOTE } from './AppShell';

const renderShell = (path = '/resources') =>
    render(
        <MemoryRouter initialEntries={[path]}>
            <AppShell title="Resources">
                <p>The page</p>
            </AppShell>
        </MemoryRouter>,
    );

const links = () =>
    within(screen.getByRole('navigation', { name: 'Screens' }))
        .getAllByRole('link')
        .map((l) => [l.textContent, l.getAttribute('href')]);

test('a dispatcher is offered the queue and the resources only', () => {
    signInAs('dispatcher');
    renderShell();
    expect(links()).toEqual([
        ['Dashboard', '/dashboard'],
        ['Resources', '/resources'],
    ]);
    expect(screen.queryByText(ADMIN_NOTE)).not.toBeInTheDocument();
});

test('an admin is also offered Providers and the Audit log, and sees the admin note', () => {
    signInAs('admin');
    renderShell();
    expect(links()).toEqual([
        ['Dashboard', '/dashboard'],
        ['Resources', '/resources'],
        ['Providers', '/admin/providers'],
        ['Audit log', '/admin/audit'],
    ]);
    expect(screen.getByText(ADMIN_NOTE)).toBeInTheDocument();
});

test('the current screen is marked, for screen readers too', () => {
    signInAs('dispatcher');
    renderShell('/resources');
    expect(screen.getByRole('link', { name: 'Resources' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Dashboard' })).not.toHaveAttribute('aria-current');
});

test('landmarks, one h1, a skip link to main, the logo home and the way out', () => {
    signInAs('dispatcher');
    renderShell();
    expect(screen.getByRole('banner')).toBeInTheDocument();
    const main = screen.getByRole('main');
    expect(main).toHaveAttribute('id', 'main');
    expect(within(main).getByRole('heading', { level: 1 })).toHaveTextContent('Resources');
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main');
    expect(screen.getByRole('link', { name: 'SamarthanSathi' })).toHaveAttribute('href', '/');
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument();
});

test('the account: the address on one line, cut with its title, and the role on its own', () => {
    signInAs('admin');
    renderShell();
    const banner = screen.getByRole('banner');
    const email = within(banner).getByTitle(/@/);
    expect(email).toHaveClass('truncate');
    expect(email.nextElementSibling).toHaveTextContent('Admin');
});
