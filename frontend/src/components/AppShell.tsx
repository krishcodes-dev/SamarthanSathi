import type { ReactNode } from 'react';
import { Link, NavLink } from 'react-router-dom';
import {
    ArrowLeft,
    Boxes,
    Building2,
    LayoutDashboard,
    ScrollText,
    ShieldAlert,
    type LucideIcon,
} from 'lucide-react';
import AccountMenu from './AccountMenu';
import LiveStatus from './LiveStatus';
import Logo from './Logo';
import useSession from '../store/useSession';

export const ADMIN_NOTE =
    'Changes here are rate-limited and undone by the daily demo reset, like everything else in this demo.';

/** The open-demo note above the admin controls; nothing for a dispatcher, who has none. */
export function AdminNote() {
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    if (!isAdmin) return null;
    return (
        <p role="note" className="notice notice-warning">
            <ShieldAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-warning" />
            {ADMIN_NOTE}
        </p>
    );
}

type Destination = { to: string; label: string; Icon: LucideIcon; admin?: boolean };

// Both roles work the queue and read the resources; admins also manage providers and read the
// audit log. What the server would refuse isn't offered.
const DESTINATIONS: Destination[] = [
    { to: '/dashboard', label: 'Dashboard', Icon: LayoutDashboard },
    { to: '/resources', label: 'Resources', Icon: Boxes },
    { to: '/admin/providers', label: 'Providers', Icon: Building2, admin: true },
    { to: '/admin/audit', label: 'Audit log', Icon: ScrollText, admin: true },
];

/**
 * The signed-in screens' frame (docs/design/README.md, ADR 0037). One header and one nav,
 * laid out per width:
 * - from 1280 px, a 220 px rail on the left: logo, links, then the account (not pinned to the
 *   foot: the demo banner above would push it off screen);
 * - 768–1279 px, a compact top bar with all of it in a row;
 * - below 768 px, a top bar (logo, account) and the links as a bottom nav.
 * A skip link leads to <main>. The page's own bar sits at the top of <main>: back link, title,
 * then the connection state (the page's `status`, e.g. the API's, beside the live stream's: one
 * place, never twice) and the page's actions. `note` adds the admin note (off for a screen that
 * changes nothing).
 */
export default function AppShell({
    title,
    subtitle,
    status,
    back,
    backLabel = 'Back',
    actions,
    note = true,
    narrow = false,
    wide = false,
    children,
}: {
    title: string;
    subtitle?: ReactNode;
    /** The page's own connection state, shown beside the live stream's */
    status?: ReactNode;
    /** A parent screen, shown as a back arrow before the title */
    back?: string;
    backLabel?: string;
    /** The page's own buttons, beside the title */
    actions?: ReactNode;
    note?: boolean;
    /** A reading-width column (the detail pages) */
    narrow?: boolean;
    /** The full width, for the workspace's queue and detail side by side */
    wide?: boolean;
    children: ReactNode;
}) {
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    const link = ({ isActive }: { isActive: boolean }) =>
        `flex min-h-11 flex-1 flex-col items-center justify-center gap-0.5 rounded-lg px-2 text-xs font-medium md:flex-none md:flex-row md:gap-2 md:px-3 md:text-sm xl:justify-start ${
            isActive ? 'bg-fg/10 text-fg' : 'text-muted hover:bg-fg/10 hover:text-fg'
        }`;

    return (
        <div className="min-h-screen xl:flex">
            <a
                href="#main"
                className="btn-primary sr-only z-50 focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
            >
                Skip to content
            </a>
            <header className="sticky top-0 z-30 flex min-h-14 items-center gap-2 border-b border-line bg-surface px-4 py-1 xl:h-screen xl:w-[220px] xl:shrink-0 xl:flex-col xl:items-stretch xl:gap-4 xl:border-b-0 xl:border-r xl:px-3 xl:py-4">
                <Logo className="xl:px-2" textClassName="md:max-lg:sr-only" />
                <nav
                    aria-label="Screens"
                    className="fixed inset-x-0 bottom-0 z-30 flex gap-1 border-t border-line bg-surface px-2 pb-[max(0.25rem,env(safe-area-inset-bottom))] pt-1 md:static md:border-0 md:bg-transparent md:p-0 xl:flex-col"
                >
                    {DESTINATIONS.filter((d) => !d.admin || isAdmin).map(({ to, label, Icon }) => (
                        <NavLink key={to} to={to} end={to === '/dashboard'} className={link}>
                            <Icon size={18} aria-hidden="true" className="shrink-0" />
                            {label}
                        </NavLink>
                    ))}
                </nav>
                <div className="ml-auto xl:ml-0 xl:border-t xl:border-line xl:pt-4">
                    <AccountMenu />
                </div>
            </header>

            <div className="min-w-0 flex-1 pb-24 md:pb-0">
                <main
                    id="main"
                    tabIndex={-1}
                    className={`mx-auto space-y-4 px-4 py-4 focus:outline-none ${narrow ? 'max-w-3xl' : wide ? 'max-w-[1600px]' : 'max-w-5xl'}`}
                >
                    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                        <div className="flex min-w-0 items-center gap-2">
                            {back && (
                                <Link
                                    to={back}
                                    className="btn-ghost -ml-3 shrink-0 px-3"
                                    aria-label={backLabel}
                                >
                                    <ArrowLeft size={20} aria-hidden="true" />
                                </Link>
                            )}
                            <div className="min-w-0">
                                <h1
                                    id="page-title"
                                    tabIndex={-1}
                                    className="truncate text-lg font-bold text-fg"
                                >
                                    {title}
                                </h1>
                                {subtitle && <div className="text-xs text-muted">{subtitle}</div>}
                            </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                            <div className="flex items-center gap-3 text-xs text-muted">
                                {status}
                                <LiveStatus />
                            </div>
                            {actions && (
                                <div className="flex flex-wrap items-center gap-2">{actions}</div>
                            )}
                        </div>
                    </div>
                    {note && <AdminNote />}
                    {children}
                </main>
            </div>
        </div>
    );
}
