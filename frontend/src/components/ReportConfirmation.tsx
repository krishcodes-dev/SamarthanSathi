import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle, Copy } from 'lucide-react';
import { NEXT_STEP } from '../utils/reportStatus';

/** Shown once a report is stored: its code, large and easy to copy, and where to check on it. */
export default function ReportConfirmation({
    code,
    onAnother,
}: {
    code: string;
    onAnother: () => void;
}) {
    const [copied, setCopied] = useState<boolean | null>(null);
    const copy = async () => {
        try {
            await navigator.clipboard.writeText(code);
            setCopied(true);
        } catch {
            setCopied(false); // no clipboard (an old browser, or permission refused)
        }
    };

    return (
        <section role="status" aria-labelledby="sent-title" className="space-y-4">
            <h2
                id="sent-title"
                className="flex items-center gap-2 text-lg font-semibold text-success"
            >
                <CheckCircle size={20} aria-hidden="true" /> Report sent
            </h2>
            <div className="rounded-lg border border-line bg-elevated p-4 text-center">
                <p className="text-sm text-muted">Your reference code</p>
                <p
                    className="mt-1 font-mono text-3xl font-bold tracking-widest text-fg"
                    data-testid="reference-code"
                >
                    {code}
                </p>
                <button onClick={copy} className="btn-secondary mt-3">
                    <Copy size={16} aria-hidden="true" /> {copied ? 'Copied' : 'Copy code'}
                </button>
                {copied === false && (
                    <p className="mt-2 text-sm text-muted">
                        Couldn't copy it: please write the code down.
                    </p>
                )}
            </div>
            <p className="text-sm text-muted">{NEXT_STEP}</p>
            <div className="flex flex-wrap gap-2">
                <Link to={`/status/${code}`} className="btn-primary">
                    Check its status
                </Link>
                <button onClick={onAnother} className="btn-ghost">
                    Send another report
                </button>
            </div>
        </section>
    );
}
