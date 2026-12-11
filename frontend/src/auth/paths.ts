/** The login page's address, remembering where to come back to. */
export function loginPath(returnTo: string): string {
    return `/login?next=${encodeURIComponent(returnTo)}`;
}

/** Where to go after signing in: a path on this site only, never another site (//evil.example). */
export function safeNext(next: string | null): string {
    return next && next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard';
}
