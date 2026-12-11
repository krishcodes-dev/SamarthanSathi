import type { ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { AlertTriangle, Loader2, ShieldX } from 'lucide-react';
import type { Role } from '../api/client';
import { loginPath } from '../auth/paths';
import useSession from '../store/useSession';
import usePageTitle from '../utils/usePageTitle';

/** A page for signed-in users only; `role` narrows it to one role (a 403 page for the rest). */
export default function RequireAuth({ role, children }: { role?: Role; children: ReactNode }) {
    const { status, user, restore } = useSession();
    const location = useLocation();

    if (status === 'restoring' || status === 'waking') {
        return (
            <main className="mx-auto max-w-xl px-4 py-16 text-center" aria-busy="true">
                <Loader2 className="mx-auto mb-4 animate-spin text-gray-500" aria-hidden="true" />
                {status === 'waking' ? (
                    <p role="status" className="text-gray-700">
                        <strong>Waking the server…</strong> This demo runs on a free server that
                        sleeps when idle and takes about a minute to wake. Your page opens as soon
                        as it answers.
                    </p>
                ) : (
                    <p role="status" className="text-gray-600">
                        Checking your sign-in…
                    </p>
                )}
            </main>
        );
    }
    if (status === 'unreachable') {
        return (
            <main className="mx-auto max-w-xl px-4 py-16">
                <div role="alert" className="notice border-red-200 bg-red-50 text-red-700">
                    <AlertTriangle size={18} aria-hidden="true" className="mt-0.5 shrink-0" />
                    <span className="flex-1">
                        <strong>Backend unreachable.</strong> The server did not answer. Try again
                        in a minute.
                    </span>
                </div>
                <button onClick={() => restore()} className="btn-secondary mt-4">
                    Try again
                </button>
            </main>
        );
    }
    if (!user) return <Navigate to={loginPath(location.pathname + location.search)} replace />;
    if (role && user.role !== role) return <Forbidden needs={role} has={user.role} />;
    return children;
}

function Forbidden({ needs, has }: { needs: Role; has: Role }) {
    usePageTitle('Not allowed');
    return (
        <main className="flex min-h-[70vh] flex-col items-center justify-center px-6 text-center">
            <ShieldX size={32} aria-hidden="true" className="mb-3 text-gray-500" />
            <h1 className="mb-2 text-2xl font-semibold text-gray-900">Not allowed</h1>
            <p className="mb-6 max-w-md text-gray-600">
                This page needs the {needs} role, and you're signed in as {has}. Sign in with the
                demo {needs} account to see it.
            </p>
            <Link to="/dashboard" className="btn-primary">
                Dashboard
            </Link>
        </main>
    );
}
