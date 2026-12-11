import { useId, type ReactNode } from 'react';

/** A titled card on a detail page. */
export default function Section({ title, children }: { title: string; children: ReactNode }) {
    const titleId = useId();
    return (
        <section className="card p-4 sm:p-5" aria-labelledby={titleId}>
            <h2 id={titleId} className="mb-3 text-base font-semibold text-gray-900">
                {title}
            </h2>
            {children}
        </section>
    );
}
