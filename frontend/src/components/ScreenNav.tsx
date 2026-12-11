import { NavLink } from 'react-router-dom';
import useSession from '../store/useSession';

/**
 * The way between the signed-in screens, by role: what the server would refuse isn't offered.
 * Both roles work the queue and read the resources; admins also manage providers and read the
 * audit log.
 */
export default function ScreenNav() {
    const isAdmin = useSession((s) => s.user?.role === 'admin');
    const link = ({ isActive }: { isActive: boolean }) =>
        `btn-ghost px-3 ${isActive ? 'bg-gray-100 text-gray-900' : ''}`;
    return (
        <nav aria-label="Screens" className="flex flex-wrap gap-1">
            <NavLink to="/dashboard" end className={link}>
                Dashboard
            </NavLink>
            <NavLink to="/resources" className={link}>
                Resources
            </NavLink>
            {isAdmin && (
                <>
                    <NavLink to="/admin/providers" className={link}>
                        Providers
                    </NavLink>
                    <NavLink to="/admin/audit" className={link}>
                        Audit log
                    </NavLink>
                </>
            )}
        </nav>
    );
}
