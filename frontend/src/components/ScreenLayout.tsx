import type { ReactNode } from 'react';
import { ShieldAlert } from 'lucide-react';
import PageHeader from './PageHeader';
import useSession from '../store/useSession';

export const ADMIN_NOTE =
    'Changes here are rate-limited and undone by the nightly demo reset, like everything else in this demo.';

/** The open-demo note above the admin controls; nothing for a dispatcher, who has none. */
export function AdminNote() {
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    if (!isAdmin) return null;
    return (
        <p role="note" className="notice border-amber-200 bg-amber-50 text-amber-900">
            <ShieldAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
            {ADMIN_NOTE}
        </p>
    );
}

/** A screen's frame: header (with the screens' navigation), the admin note, the content. A
 * screen that changes nothing (the audit log) passes `note={false}`. */
export default function ScreenLayout({
    title,
    note = true,
    children,
}: {
    title: string;
    note?: boolean;
    children: ReactNode;
}) {
    return (
        <>
            <PageHeader title={title} />
            <main className="mx-auto max-w-5xl space-y-4 px-4 py-6">
                {note && <AdminNote />}
                {children}
            </main>
        </>
    );
}
