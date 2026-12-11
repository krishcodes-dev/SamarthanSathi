import { useCallback, useEffect, useState, type FormEvent } from 'react';
import api, { type Provider } from '../../api/client';
import ScreenLayout from '../../components/ScreenLayout';
import { checkName, MAX_NAME_CHARS } from '../../utils/forms';
import usePageTitle from '../../utils/usePageTitle';

export default function AdminProviders() {
    usePageTitle('Providers');
    const [providers, setProviders] = useState<Provider[] | null>(null);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [name, setName] = useState('');
    const [createError, setCreateError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [renaming, setRenaming] = useState<string | null>(null);
    const [newName, setNewName] = useState('');
    const [renameError, setRenameError] = useState<string | null>(null);
    const [done, setDone] = useState<string | null>(null);

    const load = useCallback(async () => {
        setLoadError(null);
        try {
            setProviders(await api.listProviders());
        } catch (e) {
            setLoadError((e as Error).message);
        }
    }, []);
    useEffect(() => {
        load();
    }, [load]);

    const create = async (e: FormEvent) => {
        e.preventDefault();
        setDone(null);
        const problem = checkName(name, 'provider name');
        if (problem) return setCreateError(problem);
        setBusy(true);
        setCreateError(null);
        try {
            const created = await api.createProvider(name.trim());
            setName('');
            setDone(`Added ${created.name}.`);
            await load();
        } catch (err) {
            setCreateError(`Couldn't add it: ${(err as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    const rename = async (e: FormEvent, provider: Provider) => {
        e.preventDefault();
        setDone(null);
        const problem = checkName(newName, 'provider name');
        if (problem) return setRenameError(problem);
        setBusy(true);
        setRenameError(null);
        try {
            const renamed = await api.renameProvider(provider.id, newName.trim());
            setRenaming(null);
            setDone(`Renamed ${provider.name} to ${renamed.name}.`);
            await load();
        } catch (err) {
            setRenameError(`Couldn't rename it: ${(err as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    return (
        <ScreenLayout title="Providers">
            <section className="card p-4 sm:p-5" aria-labelledby="add-provider">
                <h2 id="add-provider" className="mb-3 text-base font-semibold">
                    Add a provider
                </h2>
                <form noValidate onSubmit={create} className="flex flex-wrap items-end gap-2">
                    <div className="min-w-0 flex-1">
                        <label htmlFor="provider-name" className="label">
                            Name
                        </label>
                        <input
                            id="provider-name"
                            className="field min-h-11"
                            value={name}
                            maxLength={MAX_NAME_CHARS}
                            placeholder="E.g., Sion Hospital ER"
                            onChange={(e) => setName(e.target.value)}
                        />
                    </div>
                    <button type="submit" className="btn-primary" disabled={busy}>
                        Add provider
                    </button>
                </form>
                {createError && (
                    <p role="alert" className="mt-2 text-sm text-red-700">
                        {createError}
                    </p>
                )}
            </section>

            {done && (
                <p role="status" className="notice border-green-200 bg-green-50 text-green-800">
                    {done}
                </p>
            )}

            <section className="card p-4 sm:p-5" aria-labelledby="provider-list">
                <h2 id="provider-list" className="mb-3 text-base font-semibold">
                    Providers{providers ? ` (${providers.length})` : ''}
                </h2>
                {loadError && (
                    <div
                        role="alert"
                        className="notice flex-wrap items-center border-red-200 bg-red-50 text-red-700"
                    >
                        <span className="flex-1">Couldn't load the providers: {loadError}</span>
                        <button onClick={load} className="btn-secondary">
                            Try again
                        </button>
                    </div>
                )}
                {!providers && !loadError && (
                    <p className="text-sm text-gray-600">Loading providers…</p>
                )}
                {providers?.length === 0 && (
                    <p className="text-sm text-gray-600">No providers yet. Add the first above.</p>
                )}
                <ul className="divide-y divide-gray-100">
                    {providers?.map((p) => (
                        <li key={p.id} className="py-2">
                            {renaming === p.id ? (
                                <form
                                    noValidate
                                    onSubmit={(e) => rename(e, p)}
                                    className="flex flex-wrap items-end gap-2"
                                >
                                    <div className="min-w-0 flex-1">
                                        <label htmlFor={`rename-${p.id}`} className="label">
                                            New name for {p.name}
                                        </label>
                                        <input
                                            id={`rename-${p.id}`}
                                            className="field min-h-11"
                                            value={newName}
                                            onChange={(e) => setNewName(e.target.value)}
                                            autoFocus
                                        />
                                    </div>
                                    <button type="submit" className="btn-primary" disabled={busy}>
                                        Save
                                    </button>
                                    <button
                                        type="button"
                                        className="btn-ghost"
                                        onClick={() => setRenaming(null)}
                                    >
                                        Cancel
                                    </button>
                                    {renameError && (
                                        <p role="alert" className="w-full text-sm text-red-700">
                                            {renameError}
                                        </p>
                                    )}
                                </form>
                            ) : (
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                    <span className="min-w-0 break-words text-sm font-medium">
                                        {p.name}
                                    </span>
                                    <button
                                        className="btn-ghost"
                                        aria-label={`Rename ${p.name}`}
                                        onClick={() => {
                                            setRenaming(p.id);
                                            setNewName(p.name);
                                            setRenameError(null);
                                        }}
                                    >
                                        Rename
                                    </button>
                                </div>
                            )}
                        </li>
                    ))}
                </ul>
            </section>
        </ScreenLayout>
    );
}
