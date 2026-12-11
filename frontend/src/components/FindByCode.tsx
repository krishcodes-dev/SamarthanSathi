import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { Loader2, Search } from 'lucide-react';
import api from '../api/client';

/** A dispatcher types a reporter's code (read out on a call, say) and lands on that request. */
export default function FindByCode() {
    const navigate = useNavigate();
    const [code, setCode] = useState('');
    const [finding, setFinding] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const find = async (e: FormEvent) => {
        e.preventDefault();
        setFinding(true);
        setError(null);
        try {
            const request = await api.findByCode(code.trim());
            navigate(`/requests/${request.id}`);
        } catch (err) {
            setError((err as Error).message);
            setFinding(false);
        }
    };

    return (
        <form onSubmit={find} role="search" aria-label="Find a request by its code">
            <div className="flex flex-wrap items-center gap-2">
                <label htmlFor="find-code" className="text-sm font-medium text-gray-700">
                    Find by code
                </label>
                <input
                    id="find-code"
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    placeholder="K7M2-9QXA"
                    autoComplete="off"
                    spellCheck={false}
                    className="field w-40 font-mono uppercase"
                />
                <button
                    type="submit"
                    disabled={finding || !code.trim()}
                    className="btn-secondary"
                    aria-label="Find"
                >
                    {finding ? (
                        <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                    ) : (
                        <Search size={16} aria-hidden="true" />
                    )}
                    Find
                </button>
            </div>
            {error && (
                <p role="alert" className="mt-2 text-sm text-red-700">
                    {error}
                </p>
            )}
        </form>
    );
}
