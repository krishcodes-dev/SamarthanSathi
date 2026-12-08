import { Link } from 'react-router-dom';

export default function NotFound() {
    return (
        <div className="min-h-screen flex flex-col items-center justify-center bg-gray-50 px-6 text-center">
            <h1 className="text-3xl font-bold text-gray-900 mb-2">Page not found</h1>
            <p className="text-gray-500 mb-6">There's nothing at this address.</p>
            <div className="flex gap-3">
                <Link
                    to="/"
                    className="px-4 py-2 bg-white border border-gray-200 rounded-md text-sm font-medium text-gray-700 hover:bg-gray-50"
                >
                    Home
                </Link>
                <Link
                    to="/dashboard"
                    className="px-4 py-2 bg-gray-900 text-white rounded-md text-sm font-medium hover:bg-gray-800"
                >
                    Dashboard
                </Link>
            </div>
        </div>
    );
}
