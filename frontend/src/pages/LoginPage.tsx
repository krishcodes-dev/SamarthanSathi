import { useEffect, useState, type FormEvent } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { Clock, Loader2, LogIn } from 'lucide-react';
import { SESSION_NOTICE, type DemoAccount } from '../auth/demoAccounts';
import { safeNext } from '../auth/paths';
import DemoAccounts from '../components/DemoAccounts';
import PublicLayout from '../components/PublicLayout';
import WakingNotice from '../components/WakingNotice';
import useSession from '../store/useSession';
import { WAKE_NOTICE_MS } from '../store/useStore';
import usePageTitle from '../utils/usePageTitle';

export default function LoginPage() {
    usePageTitle('Sign in');
    const { signIn, user } = useSession();
    const navigate = useNavigate();
    const [params] = useSearchParams();
    const next = safeNext(params.get('next'));
    // The landing page's demo buttons arrive with the account to fill in.
    const demo = (useLocation().state as { demo?: DemoAccount } | null)?.demo;
    const [email, setEmail] = useState(demo?.email ?? '');
    const [password, setPassword] = useState(demo?.password ?? '');
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [slow, setSlow] = useState(false);

    // Already signed in (a reload restored the session): go on.
    useEffect(() => {
        if (user && !busy) navigate(next, { replace: true });
    }, [user, busy, next, navigate]);

    const submit = async (e: FormEvent) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        const notice = setTimeout(() => setSlow(true), WAKE_NOTICE_MS);
        try {
            await signIn(email, password);
            navigate(next, { replace: true });
        } catch (err) {
            setError((err as Error).message);
            setBusy(false);
        } finally {
            clearTimeout(notice);
            setSlow(false);
        }
    };

    const fill = (account: DemoAccount) => {
        setEmail(account.email);
        setPassword(account.password);
        setError(null);
    };

    return (
        <PublicLayout>
            <h1 className="text-3xl font-bold text-fg">Sign in</h1>
            <p className="mb-6 mt-2 text-muted">
                The dispatcher dashboard needs an account. Use one of the demo accounts below.
            </p>

            <form onSubmit={submit} className="card space-y-4 p-4 sm:p-6">
                <div>
                    <label htmlFor="email" className="label">
                        Email
                    </label>
                    <input
                        id="email"
                        type="email"
                        autoComplete="username"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        className="field"
                    />
                </div>
                <div>
                    <label htmlFor="password" className="label">
                        Password
                    </label>
                    <input
                        id="password"
                        type="password"
                        autoComplete="current-password"
                        required
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        className="field"
                    />
                </div>
                {error && (
                    <p role="alert" className="text-sm text-danger">
                        {error}
                    </p>
                )}
                {slow && <WakingNotice then="You're signed in as soon as it answers." />}
                <button type="submit" disabled={busy} className="btn-primary w-full">
                    {busy ? (
                        <Loader2 size={16} aria-hidden="true" className="animate-spin" />
                    ) : (
                        <LogIn size={16} aria-hidden="true" />
                    )}
                    Sign in
                </button>
            </form>

            <section aria-labelledby="demo-title" className="mt-6">
                <h2 id="demo-title" className="mb-2 text-sm font-semibold text-fg">
                    Demo accounts
                </h2>
                <DemoAccounts onPick={fill} columns={1} />
                <p className="notice notice-warning mt-4">
                    <Clock size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                    {SESSION_NOTICE}
                </p>
            </section>
        </PublicLayout>
    );
}
