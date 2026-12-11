import { DEMO_ACCOUNTS, type DemoAccount } from '../auth/demoAccounts';

/** The two demo accounts, each with a button that fills the sign-in form. */
export default function DemoAccounts({
    onPick,
    columns = 2,
}: {
    onPick: (account: DemoAccount) => void;
    /** 1 in a narrow column (the login page), where two cards would break the emails */
    columns?: 1 | 2;
}) {
    return (
        <ul className={`grid gap-3 ${columns === 2 ? 'sm:grid-cols-2' : ''}`}>
            {DEMO_ACCOUNTS.map((a) => (
                <li key={a.role} className="card p-4 text-left text-sm">
                    <p className="font-semibold text-gray-900">{a.label}</p>
                    <p className="mt-1 text-gray-700">{a.can}</p>
                    <p className="mt-1 break-all text-gray-700">{a.email}</p>
                    <p className="text-gray-700">
                        Password: <code>{a.password}</code>
                    </p>
                    <button onClick={() => onPick(a)} className="btn-secondary mt-3 w-full">
                        Use the {a.label.toLowerCase()} account
                    </button>
                </li>
            ))}
        </ul>
    );
}
