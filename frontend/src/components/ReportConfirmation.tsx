import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle, Copy, Phone } from 'lucide-react';
import { NEXT_STEP } from '../utils/reportStatus';
import { EMERGENCY_LINE } from './DemoBanner';

/** Shown once a report is stored: its code, large and easy to copy, where to check on it, and how
 * updates arrive. */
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
            <div className="rounded-xl border border-line bg-elevated p-5 text-center">
                <p className="text-sm text-muted">Your reference code</p>
                <p
                    className="mt-1 break-all font-mono text-3xl font-bold tabular-nums tracking-widest text-fg sm:text-5xl"
                    data-testid="reference-code"
                >
                    {code}
                </p>
                <button onClick={copy} className="btn-secondary mt-4">
                    <Copy size={16} aria-hidden="true" /> {copied ? 'Copied' : 'Copy code'}
                </button>
                {copied === false && (
                    <p className="mt-2 text-sm text-fg">
                        Couldn't copy it: please write the code down.
                    </p>
                )}
            </div>
            <p className="text-sm text-fg">{NEXT_STEP}</p>
            <p className="text-sm text-muted">
                Updates show on its status page, here on the web: open it any time with the code.
                Reports sent on Telegram or WhatsApp get their updates as replies in the chat.
            </p>
            <div className="flex flex-col gap-2 sm:flex-row">
                <Link to={`/status/${code}`} className="btn-primary">
                    Check its status
                </Link>
                <button onClick={onAnother} className="btn-ghost">
                    Send another report
                </button>
            </div>
            <p className="flex items-start gap-2 text-sm font-medium text-fg">
                <Phone size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-danger" />
                {EMERGENCY_LINE}
            </p>
        </section>
    );
}
