import { useEffect, useId, type ReactNode } from 'react';

/** A modal dialog: labelled by its title, closed by Escape or the backdrop. */
export default function Modal({
    title,
    onClose,
    children,
}: {
    title: string;
    onClose: () => void;
    children: ReactNode;
}) {
    const titleId = useId();

    useEffect(() => {
        const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onClose]);

    return (
        <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
            onClick={(e) => e.target === e.currentTarget && onClose()}
        >
            <div
                role="dialog"
                aria-modal="true"
                aria-labelledby={titleId}
                className="card max-h-[90vh] w-full max-w-md overflow-y-auto p-6"
            >
                <h2 id={titleId} className="mb-3 text-lg font-semibold text-gray-900">
                    {title}
                </h2>
                {children}
            </div>
        </div>
    );
}
