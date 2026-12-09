import { Link } from 'react-router-dom';
import usePageTitle from '../utils/usePageTitle';

export default function NotFound() {
    usePageTitle('Page not found');
    return (
        <main className="flex min-h-[70vh] flex-col items-center justify-center px-6 text-center">
            <h1 className="mb-2 text-2xl font-semibold text-gray-900">Page not found</h1>
            <p className="mb-6 text-gray-600">There's nothing at this address.</p>
            <div className="flex gap-3">
                <Link to="/" className="btn-secondary">
                    Home
                </Link>
                <Link to="/dashboard" className="btn-primary">
                    Dashboard
                </Link>
            </div>
        </main>
    );
}
