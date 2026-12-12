/** The login page's address, remembering where to come back to. */
export function loginPath(returnTo: string): string {
    return `/login?next=${encodeURIComponent(returnTo)}`;
}

const AFTER_SIGN_IN = '/dashboard';

/**
 * Where to go after signing in: a path on this site only, never another site. Read the way the
 * browser reads it, so what it treats as another host (//evil.example, /\evil.example, a tab or
 * line break inside, /.//evil.example once resolved) can't pass.
 */
export function safeNext(next: string | null): string {
    if (!next?.startsWith('/')) return AFTER_SIGN_IN;
    const here = window.location.origin;
    let url: URL;
    try {
        url = new URL(next, here);
    } catch {
        // '//' or '/\\' starts a host, and a host it can't parse ('//[', '//a b') throws.
        return AFTER_SIGN_IN;
    }
    const path = url.pathname + url.search + url.hash;
    return url.origin === here && !path.startsWith('//') ? path : AFTER_SIGN_IN;
}
