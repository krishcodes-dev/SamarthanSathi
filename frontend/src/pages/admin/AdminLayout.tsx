import type { ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { ShieldAlert } from 'lucide-react';
import PageHeader from '../../components/PageHeader';

export const OPEN_ADMIN_NOTE =
    'Admin is open to everyone in this public demo until login arrives in Phase 7. Changes are rate-limited and undone by the nightly reset.';

/** The admin screens' frame: header, the public-demo note, and the two tabs. */
export default function AdminLayout({ title, children }: { title: string; children: ReactNode }) {
    const tab = ({ isActive }: { isActive: boolean }) =>
        `btn px-4 ${isActive ? 'bg-gray-900 text-white' : 'text-gray-700 hover:bg-gray-100'}`;
    return (
        <>
            <PageHeader title={`Admin · ${title}`} />
            <main className="mx-auto max-w-5xl space-y-4 px-4 py-6">
                <p role="note" className="notice border-amber-200 bg-amber-50 text-amber-900">
                    <ShieldAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                    {OPEN_ADMIN_NOTE}
                </p>
                <nav aria-label="Admin sections" className="flex gap-2">
                    <NavLink to="/admin/resources" className={tab}>
                        Resources
                    </NavLink>
                    <NavLink to="/admin/providers" className={tab}>
                        Providers
                    </NavLink>
                </nav>
                {children}
            </main>
        </>
    );
}
