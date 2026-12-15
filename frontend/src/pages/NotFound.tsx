import { Link } from 'react-router-dom';
import { Search } from 'lucide-react';
import PublicLayout from '../components/PublicLayout';
import usePageTitle from '../utils/usePageTitle';

export default function NotFound() {
    usePageTitle('Page not found');
    return (
        <PublicLayout>
            <div className="flex min-h-[50vh] flex-col items-center justify-center text-center">
                <p className="font-mono text-5xl font-bold tabular-nums text-brand">404</p>
                <h1 className="mt-2 text-3xl font-bold text-fg">Page not found</h1>
                <p className="mb-6 mt-2 text-muted">There's nothing at this address.</p>
                <div className="flex flex-col gap-3 sm:flex-row">
                    <Link to="/" className="btn-primary">
                        Home
                    </Link>
                    <Link to="/status" className="btn-secondary">
                        <Search size={16} aria-hidden="true" /> Check a report
                    </Link>
                </div>
            </div>
        </PublicLayout>
    );
}
