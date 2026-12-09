import { Loader2 } from 'lucide-react';

export default function LoadingSpinner({ text = 'Loading…' }: { size?: 'sm'; text?: string }) {
    return (
        <p role="status" className="flex items-center gap-2 py-4 text-sm text-gray-600">
            <Loader2 size={16} aria-hidden="true" className="animate-spin" /> {text}
        </p>
    );
}
