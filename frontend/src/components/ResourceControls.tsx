import { useState, type FormEvent } from 'react';
import { ArrowRight } from 'lucide-react';
import api, { type Provider, type Resource } from '../api/client';
import Dialog from './Dialog';
import { placeProblem, type Place, type Problem } from '../utils/resources';
import { checkReason, checkUnits, invalid, MAX_NAME_CHARS, MAX_REASON_CHARS } from '../utils/forms';
import { FieldError, FormActions } from './FormParts';

export function PlaceFields({
    idPrefix,
    value,
    onChange,
    providers,
    problem,
}: {
    idPrefix: string;
    value: Place;
    onChange: (p: Place) => void;
    providers: Provider[];
    /** The first thing wrong, shown under its field */
    problem?: Problem | null;
}) {
    const set = (key: keyof Place) => (e: { target: { value: string } }) =>
        onChange({ ...value, [key]: e.target.value });
    const say = (field: Problem['field']) => (problem?.field === field ? problem.message : null);
    const id = (field: string) => `${idPrefix}-${field}-error`;
    return (
        <>
            <div>
                <label htmlFor={`${idPrefix}-provider`} className="label">
                    Provider
                </label>
                <select
                    id={`${idPrefix}-provider`}
                    className="field min-h-11"
                    value={value.provider}
                    onChange={set('provider')}
                    {...invalid(id('provider'), say('provider'))}
                >
                    <option value="">Pick a provider</option>
                    {providers.map((p) => (
                        <option key={p.id} value={p.id}>
                            {p.name}
                        </option>
                    ))}
                </select>
                <FieldError id={id('provider')} problem={say('provider')} />
            </div>
            <div>
                <label htmlFor={`${idPrefix}-location`} className="label">
                    Place name
                </label>
                <input
                    id={`${idPrefix}-location`}
                    className="field min-h-11"
                    maxLength={MAX_NAME_CHARS}
                    value={value.location}
                    placeholder="e.g. Andheri Fire Station"
                    onChange={set('location')}
                    {...invalid(id('location'), say('location'))}
                />
                <FieldError id={id('location')} problem={say('location')} />
            </div>
            <div className="sm:col-span-2">
                <div className="grid grid-cols-2 gap-2">
                    <div>
                        <label htmlFor={`${idPrefix}-lat`} className="label">
                            Latitude
                        </label>
                        <input
                            id={`${idPrefix}-lat`}
                            className="field min-h-11"
                            inputMode="decimal"
                            value={value.lat}
                            placeholder="19.0544"
                            onChange={set('lat')}
                            {...invalid(id('coords'), say('coords'))}
                        />
                    </div>
                    <div>
                        <label htmlFor={`${idPrefix}-lng`} className="label">
                            Longitude
                        </label>
                        <input
                            id={`${idPrefix}-lng`}
                            className="field min-h-11"
                            inputMode="decimal"
                            value={value.lng}
                            placeholder="72.8419"
                            onChange={set('lng')}
                            {...invalid(id('coords'), say('coords'))}
                        />
                    </div>
                </div>
                <FieldError id={id('coords')} problem={say('coords')} />
            </div>
        </>
    );
}

type Panel = 'edit' | 'stock' | 'archive' | null;

/**
 * An admin's changes to one resource: stock, edit, archive and restore, each in the Dialog.
 * Render it for admins only (the API refuses everyone else). `onDone` gets a message for the page
 * to show after a change succeeds; the page reloads what it shows. `inList`: in a row of the
 * resources table, so the buttons are small and their names say which resource.
 */
export default function ResourceControls({
    resource: r,
    providers,
    onDone,
    inList = false,
}: {
    resource: Resource;
    providers: Provider[];
    onDone: (message: string) => void | Promise<void>;
    inList?: boolean;
}) {
    const [panel, setPanel] = useState<Panel>(null);
    const [busy, setBusy] = useState(false);
    // The API's refusal (a 409 or 422, say), shown in the open form; or a failed restore.
    const [formError, setFormError] = useState<string | null>(null);
    // The first thing wrong with what was typed, shown under its field.
    const [problem, setProblem] = useState<Problem | null>(null);
    const [place, setPlace] = useState<Place>({ provider: '', location: '', lat: '', lng: '' });
    const [direction, setDirection] = useState<1 | -1>(1);
    const [amount, setAmount] = useState('');
    const [reason, setReason] = useState('');
    const item = `${r.provider_name} at ${r.location_name}`;

    const open = (kind: Panel) => {
        setPanel(kind);
        setFormError(null);
        setProblem(null);
        setPlace({
            provider: r.provider_id,
            location: r.location_name,
            lat: String(r.latitude),
            lng: String(r.longitude),
        });
        setDirection(1);
        setAmount('');
        setReason('');
    };
    const close = () => !busy && setPanel(null);

    // Run a change; on success close the form and tell the page.
    const run = async (
        what: string,
        call: () => Promise<Resource>,
        message: (r: Resource) => string,
    ) => {
        setBusy(true);
        setFormError(null);
        try {
            const result = await call();
            setPanel(null);
            await onDone(message(result));
        } catch (e) {
            setFormError(`Couldn't ${what}: ${(e as Error).message}`);
        } finally {
            setBusy(false);
        }
    };

    const edit = (e: FormEvent) => {
        e.preventDefault();
        const wrong = placeProblem(place);
        setProblem(wrong);
        if (wrong) return;
        run(
            'save the changes',
            () =>
                api.updateResource(r.id, {
                    provider_id: place.provider,
                    location_name: place.location.trim(),
                    latitude: Number(place.lat),
                    longitude: Number(place.lng),
                }),
            (saved) => `Saved ${saved.provider_name} at ${saved.location_name}.`,
        );
    };

    // The units typed, if they are a whole number in range (else the preview waits).
    const units = checkUnits(amount, 1) ? null : Number(amount);
    const after = units === null ? null : r.quantity_available + direction * units;
    const stock = (e: FormEvent) => {
        e.preventDefault();
        const wrong: Problem | null = (() => {
            const unitsWrong = checkUnits(amount, 1);
            if (unitsWrong) return { field: 'units', message: unitsWrong };
            if (direction < 0 && Number(amount) > r.quantity_available)
                return {
                    field: 'units',
                    message: `There are only ${r.quantity_available} units to remove.`,
                };
            const reasonWrong = checkReason(reason);
            return reasonWrong ? { field: 'reason', message: reasonWrong } : null;
        })();
        setProblem(wrong);
        if (wrong) return;
        run(
            'change the stock',
            () => api.changeStock(r.id, direction * Number(amount), reason.trim()),
            (saved) =>
                `${direction > 0 ? 'Added' : 'Removed'} ${amount} at ${saved.provider_name}: ${r.quantity_available} → ${saved.quantity_available} units.`,
        );
    };

    const refusal = formError && (
        <p role="alert" className="notice notice-danger">
            {formError}
        </p>
    );
    const say = (field: Problem['field']) => (problem?.field === field ? problem.message : null);
    const named = (text: string) => (inList ? { 'aria-label': `${text}: ${item}` } : {});
    const small = inList ? 'min-h-9 px-2.5' : '';

    return (
        <>
            {/* In a list row every action is quiet and lines up under its column; red is kept for
                the archive dialog's confirm button */}
            <div className={`flex flex-wrap gap-2 ${inList ? '-ml-2.5' : 'mt-3'}`}>
                <button
                    className={`${inList ? 'btn-ghost' : 'btn-secondary'} ${small}`}
                    onClick={() => open('stock')}
                    {...named('Change stock')}
                >
                    Change stock
                </button>
                <button
                    className={`btn-ghost ${small}`}
                    onClick={() => open('edit')}
                    {...named('Edit')}
                >
                    Edit
                </button>
                {r.availability === 'archived' ? (
                    <button
                        className={`btn-ghost ${small}`}
                        disabled={busy}
                        onClick={() =>
                            run(
                                'restore it',
                                () => api.restoreResource(r.id),
                                (s) => `Restored ${s.provider_name} at ${s.location_name}.`,
                            )
                        }
                        {...named('Restore')}
                    >
                        Restore
                    </button>
                ) : (
                    <button
                        className={`btn-ghost ${inList ? 'text-muted hover:text-danger' : 'text-danger'} ${small}`}
                        onClick={() => open('archive')}
                        {...named('Archive')}
                    >
                        Archive
                    </button>
                )}
            </div>
            {!panel && refusal && <div className="mt-3">{refusal}</div>}

            {panel === 'stock' && (
                <Dialog title={`Change the stock of ${item}`} onClose={close} busy={busy}>
                    <form noValidate onSubmit={stock} className="space-y-4">
                        <fieldset>
                            <legend className="label">Change</legend>
                            <div className="flex gap-2">
                                {([1, -1] as const).map((d) => (
                                    <label
                                        key={d}
                                        className={`btn border ${direction === d ? 'border-brand bg-brand text-canvas' : 'border-control bg-transparent text-fg'} cursor-pointer has-[:focus-visible]:outline has-[:focus-visible]:outline-[3px] has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring`}
                                    >
                                        <input
                                            type="radio"
                                            name={`direction-${r.id}`}
                                            className="sr-only"
                                            checked={direction === d}
                                            onChange={() => setDirection(d)}
                                        />
                                        {d > 0 ? '+ Add' : '− Remove'}
                                    </label>
                                ))}
                            </div>
                        </fieldset>
                        <div>
                            <label htmlFor={`amount-${r.id}`} className="label">
                                Units to {direction > 0 ? 'add' : 'remove'}
                            </label>
                            <input
                                id={`amount-${r.id}`}
                                type="number"
                                inputMode="numeric"
                                min={1}
                                className="field min-h-11 w-32"
                                value={amount}
                                onChange={(e) => setAmount(e.target.value)}
                                autoFocus
                                {...invalid(`amount-${r.id}-error`, say('units'))}
                            />
                            <FieldError id={`amount-${r.id}-error`} problem={say('units')} />
                        </div>
                        <div>
                            <label htmlFor={`reason-${r.id}`} className="label">
                                Reason (required)
                            </label>
                            <input
                                id={`reason-${r.id}`}
                                className="field min-h-11"
                                maxLength={MAX_REASON_CHARS}
                                value={reason}
                                placeholder={
                                    direction > 0
                                        ? 'e.g. truck arrived from the depot'
                                        : 'e.g. damaged in transit'
                                }
                                onChange={(e) => setReason(e.target.value)}
                                {...invalid(`reason-${r.id}-error`, say('reason'))}
                            />
                            <FieldError id={`reason-${r.id}-error`} problem={say('reason')} />
                        </div>
                        {/* The result before it is sent */}
                        <p
                            aria-live="polite"
                            data-testid="stock-preview"
                            className="flex items-center gap-2 rounded-lg bg-surface px-3 py-2 text-sm text-muted"
                        >
                            In stock:{' '}
                            <strong className="tabular-nums text-fg">{r.quantity_available}</strong>
                            {after !== null && after >= 0 && (
                                <>
                                    <ArrowRight size={14} aria-hidden="true" />
                                    <span className="sr-only">{' becomes '}</span>
                                    <strong className="tabular-nums text-fg">{after}</strong>
                                </>
                            )}
                            <span className="sr-only">{' units'}</span>
                        </p>
                        {refusal}
                        <FormActions>
                            <button type="button" className="btn-ghost" onClick={close}>
                                Cancel
                            </button>
                            <button type="submit" className="btn-primary" disabled={busy}>
                                {direction > 0 ? 'Add units' : 'Remove units'}
                            </button>
                        </FormActions>
                    </form>
                </Dialog>
            )}

            {panel === 'edit' && (
                <Dialog title={`Edit ${item}`} onClose={close} busy={busy} wide>
                    <form noValidate onSubmit={edit} className="grid gap-4 sm:grid-cols-2">
                        <PlaceFields
                            idPrefix={`edit-${r.id}`}
                            value={place}
                            onChange={setPlace}
                            providers={providers}
                            problem={problem}
                        />
                        <p className="text-xs text-muted sm:col-span-2">
                            The type and the stock aren't edited here: stock moves with Change
                            stock, and a different type is a new resource.
                        </p>
                        {refusal && <div className="sm:col-span-2">{refusal}</div>}
                        <div className="sm:col-span-2">
                            <FormActions>
                                <button type="button" className="btn-ghost" onClick={close}>
                                    Cancel
                                </button>
                                <button type="submit" className="btn-primary" disabled={busy}>
                                    Save changes
                                </button>
                            </FormActions>
                        </div>
                    </form>
                </Dialog>
            )}

            {panel === 'archive' && (
                <Dialog title={`Archive ${item}?`} onClose={close} busy={busy}>
                    <p className="text-sm text-muted">
                        {item} won't be matched or dispatched until it's restored. Its dispatch
                        history stays.
                    </p>
                    <div className="mt-3">{refusal}</div>
                    <FormActions>
                        <button className="btn-ghost" onClick={close}>
                            Keep it
                        </button>
                        <button
                            className="btn-danger"
                            disabled={busy}
                            onClick={() =>
                                run(
                                    'archive it',
                                    () => api.archiveResource(r.id),
                                    (s) => `Archived ${s.provider_name} at ${s.location_name}.`,
                                )
                            }
                        >
                            Archive
                        </button>
                    </FormActions>
                </Dialog>
            )}
        </>
    );
}
