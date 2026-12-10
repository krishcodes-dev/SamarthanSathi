import type { ReactNode } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import AccountMenu from './AccountMenu';
import useSession from '../store/useSession';

/** The header of the dispatcher's pages: back, title, and the way to the other screens. */
export default function PageHeader({
    title,
    back = '/dashboard',
    backLabel = 'Back to the dashboard',
    subtitle,
}: {
    title: string;
    back?: string;
    backLabel?: string;
    subtitle?: ReactNode;
}) {
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    const nav = ({ isActive }: { isActive: boolean }) =>
        `btn-ghost px-3 ${isActive ? 'bg-gray-100 text-gray-900' : ''}`;
    return (
        <header className="border-b border-gray-200 bg-white">
            <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-3">
                <div className="flex min-w-0 items-center gap-2">
                    <Link
                        to={back}
                        className="btn-ghost -ml-3 shrink-0 px-3"
                        aria-label={backLabel}
                    >
                        <ArrowLeft size={20} aria-hidden="true" />
                    </Link>
                    <div className="min-w-0">
                        <h1 className="truncate text-lg font-semibold text-gray-900">{title}</h1>
                        {subtitle && <p className="text-xs text-gray-600">{subtitle}</p>}
                    </div>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                    <nav aria-label="Screens" className="flex gap-1">
                        <NavLink to="/dashboard" end className={nav}>
                            Dashboard
                        </NavLink>
                        {isAdmin && (
                            <NavLink to="/admin" className={nav}>
                                Admin
                            </NavLink>
                        )}
                    </nav>
                    <AccountMenu />
                </div>
            </div>
        </header>
    );
}
