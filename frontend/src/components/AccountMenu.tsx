import { useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import useSession from '../store/useSession';
import LiveStatus from './LiveStatus';

/** The live state, who is signed in, and the way out; nothing when signed out. In a row in the
 * top bar, stacked at the foot of the rail (AppShell). */
export default function AccountMenu() {
    const { user, signOut } = useSession();
    const navigate = useNavigate();
    if (!user) return null;
    return (
        <div className="flex items-center gap-2 xl:flex-col xl:items-stretch xl:gap-1">
            <span className="xl:px-2">
                <LiveStatus />
            </span>
            <span className="hidden break-all px-2 text-xs text-muted xl:block">
                {user.email} · {user.role}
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
