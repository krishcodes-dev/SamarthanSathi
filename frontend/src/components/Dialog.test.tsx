import { useState } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import Dialog from './Dialog';

function Harness({ busy = false, nested = false }: { busy?: boolean; nested?: boolean }) {
    const [open, setOpen] = useState(false);
    const [inner, setInner] = useState(false);
    return (
        <div data-testid="page">
            <button onClick={() => setOpen(true)}>Open</button>
            <button>Elsewhere</button>
            {open && (
                <Dialog title="Edit the place" busy={busy} onClose={() => setOpen(false)}>
                    <label htmlFor="place">Place</label>
                    <input id="place" />
                    {nested && <button onClick={() => setInner(true)}>More</button>}
                    <button>Save</button>
                    {inner && (
                        <Dialog title="Inner" onClose={() => setInner(false)}>
                            <button>Inner action</button>
                        </Dialog>
                    )}
                </Dialog>
            )}
        </div>
    );
}

const open = async () => {
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    return screen.getByRole('dialog', { name: 'Edit the place' });
};

test('it is a labelled modal dialog, and focus moves to its first control', async () => {
    render(<Harness />);
    const dialog = await open();
    expect(dialog.tagName).toBe('DIALOG');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByLabelText('Place')).toHaveFocus();
});

test('Tab and Shift+Tab stay inside', async () => {
    render(<Harness />);
    await open();
    await userEvent.click(screen.getByRole('button', { name: 'Save' })); // the last control
    await userEvent.tab();
    expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus(); // back to the first
    await userEvent.tab({ shift: true });
    expect(screen.getByRole('button', { name: 'Save' })).toHaveFocus();
});

test('Escape closes it, and focus returns to the button that opened it', async () => {
    render(<Harness />);
    await open();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open' })).toHaveFocus();
});

test('Escape and the close button do nothing while a request is in flight', async () => {
    render(<Harness busy />);
    const dialog = await open();
    await userEvent.keyboard('{Escape}');
    expect(dialog).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Close' })).toBeDisabled();
});

test('the page behind is inert while it is open, and not after', async () => {
    render(<Harness />);
    await open();
    const page = screen.getByTestId('page').parentElement!; // the render container, under <body>
    expect(page.inert).toBe(true);
    await userEvent.keyboard('{Escape}');
    expect(page.inert).toBe(false);
});

test('a nested dialog closes alone on Escape, and the outer one is inert meanwhile', async () => {
    render(<Harness nested />);
    const outer = await open();
    await userEvent.click(screen.getByRole('button', { name: 'More' }));
    expect(screen.getByRole('button', { name: 'Inner action' })).toHaveFocus();
    expect(outer.parentElement!.inert).toBe(true);
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Inner' })).not.toBeInTheDocument();
    expect(outer).toBeInTheDocument();
    expect(outer.parentElement!.inert).toBe(false);
    expect(screen.getByRole('button', { name: 'More' })).toHaveFocus();
});

test('below 768 px it fills the screen; from 768 px it is a centred panel', async () => {
    render(<Harness />);
    const dialog = await open();
    // Unprefixed classes apply below md (768 px); md: ones from 768 px.
    expect(dialog).toHaveClass('inset-0', 'h-full', 'w-full', 'max-w-none', 'm-0');
    expect(dialog).toHaveClass('md:m-auto', 'md:h-fit', 'md:max-w-md', 'md:rounded-xl');
});
