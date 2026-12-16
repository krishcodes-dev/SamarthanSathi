import { useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import useSession from '../store/useSession';

const ROLE_LABEL = { admin: 'Admin', dispatcher: 'Dispatcher' } as const;

/** Who is signed in, and the way out; nothing when signed out. In a row in the top bar, stacked
 * in the rail (AppShell). The live state is in the page's own bar. */
export default function AccountMenu() {
    const { user, signOut } = useSession();
    const navigate = useNavigate();
    if (!user) return null;
    return (
        <div className="flex items-center gap-2 xl:flex-col xl:items-stretch xl:gap-1">
            {/* One line each: a long address ends in an ellipsis, in full in its title */}
            <span className="hidden min-w-0 px-2 text-xs xl:block">
                <span className="block truncate text-fg" title={user.email}>
                    {user.email}
                </span>
                <span className="block text-muted">{ROLE_LABEL[user.role]}</span>
            </span>
            <button
                onClick={async () => {
                    await signOut();
                    navigate('/login', { replace: true });
                }}
                className="btn-ghost px-3 xl:justify-start"
            >
                <LogOut size={16} aria-hidden="true" />
                <span className="sr-only xl:not-sr-only">Sign out</span>
            </button>
        </div>
    );
}
