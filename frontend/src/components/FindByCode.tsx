import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { Loader2, Search } from 'lucide-react';
import api from '../api/client';

/**
 * `onFound` decides where the request opens (the workspace: its pane from 1280 px); without it,
 * its page, with focus on the page's heading.
 *
 * A dispatcher types a reporter's code (read out on a call, say) and presses Enter to land on that
 * request. Compact, for the page's bar: an icon, the field and its (screen-reader) label. The
 * placeholder is an example, plainly not a value: muted, in the body font, not in capitals.
 */
export default function FindByCode({ onFound }: { onFound?: (id: string) => void }) {
    const navigate = useNavigate();
    const [code, setCode] = useState('');
    const [finding, setFinding] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const find = async (e: FormEvent) => {
        e.preventDefault();
        if (!code.trim() || finding) return;
        setFinding(true);
        setError(null);
        try {
            const request = await api.findByCode(code.trim());
            if (onFound) {
                onFound(request.id);
                setFinding(false);
                setCode('');
            } else navigate(`/requests/${request.id}`, { state: { focusHeading: true } });
        } catch (err) {
            setError((err as Error).message);
            setFinding(false);
        }
    };

    const Icon = finding ? Loader2 : Search;
    return (
        <form
            onSubmit={find}
            role="search"
            aria-label="Find a request by its code"
            className="relative"
        >
            <label htmlFor="find-code" className="sr-only">
                Find by code
            </label>
            <Icon
                size={16}
                aria-hidden="true"
                className={`pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted ${finding ? 'animate-spin' : ''}`}
            />
            <input
                id="find-code"
                type="search"
                enterKeyHint="search"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="e.g. K7M2-9QXA"
                autoComplete="off"
                spellCheck={false}
                aria-describedby={error ? 'find-code-error' : undefined}
                aria-invalid={error ? true : undefined}
                className="field min-h-10 w-48 py-1.5 pl-9 font-mono uppercase placeholder:font-sans placeholder:normal-case"
            />
            {error && (
                <p
                    id="find-code-error"
                    role="alert"
                    className="absolute right-0 top-full z-20 mt-1 w-64 rounded-lg border border-danger/40 bg-elevated px-3 py-2 text-sm text-danger"
                >
                    {error}
                </p>
            )}
        </form>
    );
}
