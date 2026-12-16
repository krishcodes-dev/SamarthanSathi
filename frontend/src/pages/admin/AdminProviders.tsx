import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { ArrowDown, ArrowUp, ChevronsUpDown, Plus, Search } from 'lucide-react';
import api, { type Provider } from '../../api/client';
import AppShell from '../../components/AppShell';
import Dialog from '../../components/Dialog';
import { FieldError, FormActions } from '../../components/FormParts';
import RelativeTime from '../../components/RelativeTime';
import { checkName, invalid, MAX_NAME_CHARS } from '../../utils/forms';
import useMinWidth from '../../utils/useMinWidth';
import usePageTitle from '../../utils/usePageTitle';

// From this width the providers are a table; below it, cards (as on the resources screen).
const TABLE_PX = 1024;

type SortKey = 'name' | 'added';

/**
 * The providers, for admins: add one and rename one, each in the Dialog, with the name checked
 * under its field and the API's refusal (a clash of names is a 409) kept in the open form. The
 * name search and the column sort work over the loaded rows ("in this list").
 */
export default function AdminProviders() {
    usePageTitle('Providers');
    const table = useMinWidth(TABLE_PX);
    const [providers, setProviders] = useState<Provider[] | null>(null);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [search, setSearch] = useState('');
    const [sort, setSort] = useState<{ key: SortKey; up: boolean } | null>(null);
    // The form open: a new provider (null target) or a rename (the provider)
    const [form, setForm] = useState<{ target: Provider | null } | null>(null);
    const [name, setName] = useState('');
    const [problem, setProblem] = useState<string | null>(null);
    const [refusal, setRefusal] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [done, setDone] = useState('');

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

    const open = (target: Provider | null) => {
        setForm({ target });
        setName(target?.name ?? '');
        setProblem(null);
        setRefusal(null);
    };
    const close = () => !busy && setForm(null);

    const save = async (e: FormEvent) => {
        e.preventDefault();
        if (!form) return;
        const wrong = checkName(name, 'provider name');
        setProblem(wrong);
        if (wrong) return;
        setBusy(true);
        setRefusal(null);
        const { target } = form;
        try {
            if (target) {
                const renamed = await api.renameProvider(target.id, name.trim());
                setDone(`Renamed ${target.name} to ${renamed.name}.`);
            } else {
                const created = await api.createProvider(name.trim());
                setDone(`Added ${created.name}.`);
            }
            setForm(null);
            await load();
        } catch (err) {
            setRefusal(`Couldn't ${target ? 'rename it' : 'add it'}: ${(err as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    const all = providers ?? [];
    const shown = all
        .filter((p) => p.name.toLowerCase().includes(search.trim().toLowerCase()))
        .sort((a, b) => {
            if (!sort) return 0; // the API's order
            const order =
                sort.key === 'name'
                    ? a.name.localeCompare(b.name)
                    : a.created_at.localeCompare(b.created_at);
            return sort.up ? order : -order;
        });
    const sortBy = (key: SortKey) =>
        setSort((s) => (s?.key === key ? { key, up: !s.up } : { key, up: key === 'name' }));
    const header = (key: SortKey, label: string) => {
        const Icon = sort?.key !== key ? ChevronsUpDown : sort.up ? ArrowUp : ArrowDown;
        return (
            <th
                scope="col"
                aria-sort={sort?.key === key ? (sort.up ? 'ascending' : 'descending') : undefined}
                className="sticky top-14 z-10 border-b border-line bg-canvas py-2 pr-3 xl:top-0"
            >
                <button
                    type="button"
                    onClick={() => sortBy(key)}
                    className="inline-flex min-h-8 items-center gap-1 rounded text-xs font-semibold text-muted hover:text-fg"
                >
                    {label}
                    <Icon size={12} aria-hidden="true" />
                </button>
            </th>
        );
    };
    const rename = (p: Provider) => (
        <button
            className="btn-ghost -ml-2.5 min-h-8 px-2.5 py-1"
            aria-label={`Rename ${p.name}`}
            onClick={() => open(p)}
        >
            Rename
        </button>
    );

    return (
        <AppShell
            title="Providers"
            actions={
                <button className="btn-primary min-h-10" onClick={() => open(null)}>
                    <Plus size={16} aria-hidden="true" /> Add a provider
                </button>
            }
        >
            {/* Each change confirmed politely; there from the start, so it is announced */}
            <p role="status" className={done ? 'notice notice-success' : 'sr-only'}>
                {done}
            </p>

            <div className="flex flex-wrap items-center gap-3">
                <span className="relative flex items-center">
                    <label htmlFor="provider-search" className="sr-only">
                        Name, in this list
                    </label>
                    <Search
                        size={14}
                        aria-hidden="true"
                        className="pointer-events-none absolute left-2.5 text-muted"
                    />
                    <input
                        id="provider-search"
                        type="search"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                        placeholder="Name"
                        autoComplete="off"
                        className="field min-h-9 w-56 py-1 pl-8 md:text-sm"
                    />
                </span>
                <p className="text-xs text-muted">
                    Showing {shown.length} of {all.length} providers in this list
                    {sort && `, sorted by ${sort.key === 'name' ? 'name' : 'date added'}`}
                </p>
            </div>

            {loadError && (
                <div role="alert" className="notice notice-danger flex-wrap items-center">
                    <span className="flex-1">Couldn't load the providers: {loadError}</span>
                    <button onClick={load} className="btn-secondary">
                        Try again
                    </button>
                </div>
            )}
            {!providers && !loadError && <p className="text-sm text-muted">Loading providers…</p>}
            {providers && shown.length === 0 && (
                <p className="card p-6 text-center text-sm text-muted">
                    {all.length === 0
                        ? 'No providers yet. Add the first one.'
                        : 'Nothing in this list matches the search.'}
                </p>
            )}

            {shown.length > 0 &&
                (table ? (
                    <table className="w-full border-separate border-spacing-0 text-left text-sm">
                        <caption className="sr-only">
                            Providers in this list. The column buttons sort these rows only.
                        </caption>
                        <thead>
                            <tr>
                                {header('name', 'Name')}
                                {header('added', 'Added')}
                                <th
                                    scope="col"
                                    className="sticky top-14 z-10 border-b border-line bg-canvas py-2 text-xs font-semibold text-muted xl:top-0"
                                >
                                    Changes
                                </th>
                            </tr>
                        </thead>
                        <tbody>
                            {shown.map((p) => (
                                <tr key={p.id} className="hover:bg-surface">
                                    <td className="break-words border-b border-line py-1.5 pr-3 font-medium">
                                        {p.name}
                                    </td>
                                    <td className="border-b border-line py-1.5 pr-3 text-muted">
                                        <RelativeTime iso={p.created_at} />
                                    </td>
                                    <td className="border-b border-line py-1.5">{rename(p)}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                ) : (
                    <ul className="space-y-2" aria-label="Providers in this list">
                        {shown.map((p) => (
                            <li
                                key={p.id}
                                className="card flex flex-wrap items-center justify-between gap-2 p-3"
                            >
                                <span className="min-w-0">
                                    <span className="block break-words text-sm font-medium">
                                        {p.name}
                                    </span>
                                    <span className="text-xs text-muted">
                                        Added <RelativeTime iso={p.created_at} />
                                    </span>
                                </span>
                                {rename(p)}
                            </li>
                        ))}
                    </ul>
                ))}

            {form && (
                <Dialog
                    title={form.target ? `Rename ${form.target.name}` : 'Add a provider'}
                    onClose={close}
                    busy={busy}
                >
                    <form noValidate onSubmit={save}>
                        <label htmlFor="provider-name" className="label">
                            {form.target ? 'New name' : 'Name'}
                        </label>
                        <input
                            id="provider-name"
                            className="field min-h-11"
                            value={name}
                            maxLength={MAX_NAME_CHARS}
                            placeholder="e.g. Sion Hospital ER"
                            onChange={(e) => setName(e.target.value)}
                            autoFocus
                            {...invalid('provider-name-error', problem)}
                        />
                        <FieldError id="provider-name-error" problem={problem} />
                        {refusal && (
                            <p role="alert" className="notice notice-danger mt-3">
                                {refusal}
                            </p>
                        )}
                        <FormActions>
                            <button type="button" className="btn-ghost" onClick={close}>
                                Cancel
                            </button>
                            <button type="submit" className="btn-primary" disabled={busy}>
                                {form.target ? 'Save' : 'Add provider'}
                            </button>
                        </FormActions>
                    </form>
                </Dialog>
            )}
        </AppShell>
    );
}
