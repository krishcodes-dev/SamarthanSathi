import { Link } from 'react-router-dom';
import { Phone } from 'lucide-react';
import CreateRequestForm from '../components/CreateRequestForm';
import { EMERGENCY_LINE } from '../components/DemoBanner';
import PublicLayout from '../components/PublicLayout';
import TelegramLink from '../components/TelegramLink';
import usePageTitle from '../utils/usePageTitle';

// The report form on a page of its own, for a reporter who isn't a dispatcher. Same form, same API
// as the dashboard's "New report". Once sent, the form shows the report's code.
export default function ReportPage() {
    usePageTitle('Report a need');
    return (
        <PublicLayout>
            <h1 className="text-3xl font-bold text-fg">Report a need</h1>
            <p className="mt-2 text-muted">
                Describe what is needed and where, in your own words. You'll see what was understood
                before anything is sent. This is a demo: please use made-up details.
            </p>
            <p role="note" className="notice notice-danger mb-6 mt-4 font-medium">
                <Phone size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-danger" />
                {EMERGENCY_LINE}
            </p>
            <div className="card p-4 sm:p-6">
                <CreateRequestForm />
            </div>
            <p className="mt-6 text-sm text-fg">
                Already sent one?{' '}
                <Link to="/status" className="link">
                    Check a report
                </Link>
            </p>
            <TelegramLink className="mt-2" />
        </PublicLayout>
    );
}
