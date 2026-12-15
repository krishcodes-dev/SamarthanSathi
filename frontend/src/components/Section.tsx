import { useId, type ReactNode } from 'react';

/** A titled card on a detail page; `level` 3 when it sits under the workspace's h2. */
export default function Section({
    title,
    level = 2,
    children,
}: {
    title: string;
    level?: 2 | 3;
    children: ReactNode;
}) {
    const titleId = useId();
    const Heading = level === 3 ? 'h3' : 'h2';
    return (
        <section className="card p-4 sm:p-5" aria-labelledby={titleId}>
            <Heading id={titleId} className="mb-3 text-base font-semibold text-fg">
                {title}
            </Heading>
            {children}
        </section>
    );
}
