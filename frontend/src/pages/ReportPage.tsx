import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import CreateRequestForm from '../components/CreateRequestForm';
import usePageTitle from '../utils/usePageTitle';

// The report form on a page of its own, for a reporter who isn't a dispatcher. Same form, same API
// as the dashboard's "New report".
export default function ReportPage() {
    usePageTitle('Report a need');
    const [sent, setSent] = useState(false);
    return (
        <main className="mx-auto max-w-xl px-4 py-6">
            <Link to="/" className="btn-ghost -ml-3 px-3">
                <ArrowLeft size={18} aria-hidden="true" /> Home
            </Link>
            <h1 className="mt-2 text-2xl font-semibold text-gray-900">Report a need</h1>
            <p className="mb-6 mt-1 text-sm text-gray-600">
                Describe what is needed and where, in your own words. You'll see what was understood
                before anything is sent. This is a demo: please use made-up details.
            </p>
            <div className="card p-4 sm:p-6">
                <CreateRequestForm onSuccess={() => setSent(true)} />
            </div>
            {sent && (
                <p className="mt-4 text-sm text-gray-700">
                    It is now in the{' '}
                    <Link to="/dashboard" className="font-medium text-blue-700 underline">
                        dispatcher queue
                    </Link>
                    .
                </p>
            )}
        </main>
    );
}
