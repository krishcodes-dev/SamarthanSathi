import { useEffect, useId, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';

// What Tab can reach inside the dialog.
const FOCUSABLE =
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * The one modal dialog (ADR 0037): a native <dialog> opened with showModal(), which gives the top
 * layer, the backdrop and an inert page in browsers. A few lines on top make the behaviour the
 * same everywhere (and testable in jsdom, which has no showModal):
 * - focus moves in (the first [autofocus] element, else the first control, else the dialog);
 * - Tab and Shift+Tab wrap inside it;
 * - Escape closes it, unless `busy` (a request in flight);
 * - every other child of <body> is `inert` while it's open, nested dialogs included;
 * - focus returns to the element that opened it.
 * Below 768 px it fills the screen; from 768 px it's a centred panel.
 */
export default function Dialog({
    title,
    onClose,
    busy = false,
    wide = false,
    children,
}: {
    title: ReactNode;
    onClose: () => void;
    /** A request is in flight: Escape and the close button do nothing. */
    busy?: boolean;
    wide?: boolean;
    children: ReactNode;
}) {
    const ref = useRef<HTMLDialogElement>(null);
    const titleId = useId();
    // The latest values, for the listeners set up once on open.
    const latest = useRef({ busy, onClose });
    useEffect(() => {
        latest.current = { busy, onClose };
    });

    useEffect(() => {
        const dialog = ref.current;
        if (!dialog) return;
        const opener = document.activeElement as HTMLElement | null;
        if (typeof dialog.showModal === 'function') dialog.showModal();
        else dialog.setAttribute('open', '');

        // The page behind can't be focused, clicked or read while the dialog is open.
        const host = dialog.parentElement;
        const madeInert = [...document.body.children].filter(
            (el): el is HTMLElement =>
                el instanceof HTMLElement && el !== host && !el.contains(dialog) && !el.inert,
        );
        madeInert.forEach((el) => (el.inert = true));

        const first =
            dialog.querySelector<HTMLElement>('[autofocus]') ??
            dialog.querySelector<HTMLElement>(`.dialog-body :is(${FOCUSABLE})`) ??
            dialog;
        first.focus();

        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                // Ours, not the browser's close request: it can't be cancelled twice in a row.
                e.preventDefault();
                e.stopPropagation();
                if (!latest.current.busy) latest.current.onClose();
            } else if (e.key === 'Tab') {
                const items = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)];
                if (items.length === 0) return e.preventDefault();
                const [head, tail] = [items[0], items[items.length - 1]];
                const at = document.activeElement;
                if (e.shiftKey && (at === head || at === dialog)) {
                    e.preventDefault();
                    tail.focus();
                } else if (!e.shiftKey && at === tail) {
                    e.preventDefault();
                    head.focus();
                }
            }
        };
        const onCancel = (e: Event) => e.preventDefault(); // Escape is handled above
        dialog.addEventListener('keydown', onKeyDown);
        dialog.addEventListener('cancel', onCancel);
        return () => {
            dialog.removeEventListener('keydown', onKeyDown);
            dialog.removeEventListener('cancel', onCancel);
            if (typeof dialog.close === 'function' && dialog.open) dialog.close();
            madeInert.forEach((el) => (el.inert = false));
            if (opener?.isConnected) opener.focus();
        };
    }, []);

    return createPortal(
        <div>
            <dialog
                ref={ref}
                aria-labelledby={titleId}
                aria-modal="true"
                tabIndex={-1}
                className={`fixed inset-0 m-0 h-full max-h-none w-full max-w-none overflow-y-auto bg-elevated p-0 text-fg backdrop:bg-canvas/80 md:m-auto md:h-fit md:max-h-[90vh] md:rounded-xl md:border md:border-line ${wide ? 'md:max-w-lg' : 'md:max-w-md'}`}
            >
                <div className="flex items-start justify-between gap-2 px-4 pt-4 md:px-6 md:pt-6">
                    <h2 id={titleId} className="pt-2 text-lg font-semibold text-fg">
                        {title}
                    </h2>
                    <button
                        type="button"
                        onClick={onClose}
                        disabled={busy}
                        className="btn-ghost -mr-2 shrink-0 px-3"
                        aria-label="Close"
                    >
                        <X size={20} aria-hidden="true" />
                    </button>
                </div>
                <div className="dialog-body px-4 pb-6 pt-2 md:px-6">{children}</div>
            </dialog>
        </div>,
        document.body,
    );
}
