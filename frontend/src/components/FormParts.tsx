import type { ReactNode } from 'react';

/** A field's own error, under it: the field points at it with utils/forms' `invalid`. */
export function FieldError({ id, problem }: { id: string; problem?: string | null }) {
    if (!problem) return null;
    return (
        <p id={id} role="alert" className="mt-1 text-sm text-danger">
            {problem}
        </p>
    );
}

/** A form's buttons: a bar stuck to the foot of the full-screen dialog on a phone, above the
 * home indicator (the safe area), and a plain row from 768 px (`.dialog-actions`). */
export function FormActions({ children }: { children: ReactNode }) {
    return <div className="dialog-actions">{children}</div>;
}
