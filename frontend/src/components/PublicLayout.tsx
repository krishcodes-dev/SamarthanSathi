import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import Logo from './Logo';

/** The public pages' frame (report, status, sign-in, 404): the logo home, the two public ways
 * in, and one reading-width column, over a quieter echo of the landing's atmosphere from 1024 px.
 * Mobile first. */
export default function PublicLayout({ children }: { children: ReactNode }) {
    return (
        <>
            <header className="border-b border-line bg-surface">
                <nav
                    aria-label="Main"
                    className="mx-auto flex max-w-xl items-center gap-1 px-4 py-1"
                >
                    <Logo textClassName="max-sm:sr-only" />
                    <Link to="/report" className="btn-ghost ml-auto whitespace-nowrap px-3">
                        Report a need
                    </Link>
                    <Link to="/status" className="btn-ghost whitespace-nowrap px-3">
                        Check a report
                    </Link>
                </nav>
            </header>
            {/* From 1024 px a quiet glow and grid behind the column (index.css), so the page
                isn't bare; the column's width doesn't change */}
            <div className="page-atmosphere min-h-[calc(100vh-6rem)]">
                <main id="main" className="mx-auto max-w-xl px-4 py-6">
                    {children}
                </main>
            </div>
        </>
    );
}
