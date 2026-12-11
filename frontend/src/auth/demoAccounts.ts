import type { Role } from '../api/client';

export type DemoAccount = {
    role: Role;
    label: string;
    /** What the role can do, in one line */
    can: string;
    email: string;
    password: string;
};

// The seeded demo accounts (backend/seed_resources.py). These passwords are public on purpose:
// anyone can try the dashboard with them, and the nightly reset restores them.
export const DEMO_ACCOUNTS: DemoAccount[] = [
    {
        role: 'dispatcher',
        label: 'Dispatcher',
        can: 'Works the queue: dispatches, status and quantity changes; reads the resources.',
        email: 'dispatcher@samarthansathi.demo',
        password: 'demo-dispatcher-2026', // pragma: allowlist secret (published demo password)
    },
    {
        role: 'admin',
        label: 'Admin',
        can: 'Everything a dispatcher does, plus resources, providers and the audit log.',
        email: 'admin@samarthansathi.demo',
        password: 'demo-admin-2026', // pragma: allowlist secret (published demo password)
    },
];

export const SESSION_NOTICE =
    'Every session ends at the nightly demo reset, which empties the data: sign in again after it.';
