import type { ReactNode } from 'react';
import { Inbox } from 'lucide-react';

export default function EmptyState({
    title,
    message,
    action = null,
}: {
    title: string;
    message: string;
    action?: ReactNode;
}) {
    return (
        <div className="card flex flex-col items-center p-10 text-center">
            <Inbox size={40} aria-hidden="true" className="mb-3 text-gray-400" />
            <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
            <p className="mb-6 mt-1 text-sm text-gray-600">{message}</p>
            {action}
        </div>
    );
}
