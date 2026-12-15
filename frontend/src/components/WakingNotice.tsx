import BrandLoader from './BrandLoader';

/**
 * The free server is asleep: the brand loader beside what is happening and what was observed
 * (docs/deploy.md §9, measured 2026-12-11). Observed, not promised; never a progress bar.
 * `then` says what happens once it answers.
 */
export default function WakingNotice({ then }: { then: string }) {
    return (
        <div role="status" className="flex items-center gap-4 text-left">
            <BrandLoader />
            <p className="text-sm text-fg">
                <strong>Waking the server…</strong> This demo runs on a free server that sleeps
                after 15 idle minutes. Waking it took about 36 s when measured on 11 December 2026,
                and can take longer. {then}
            </p>
        </div>
    );
}
