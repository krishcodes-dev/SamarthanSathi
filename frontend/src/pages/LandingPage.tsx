import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
    ArrowRight,
    Clock,
    ExternalLink,
    Globe,
    Menu,
    MessageCircle,
    Search,
    Send,
} from 'lucide-react';
import { SESSION_NOTICE } from '../auth/demoAccounts';
import { EMERGENCY_LINE } from '../components/DemoBanner';
import DemoAccounts from '../components/DemoAccounts';
import EntityPanel from '../components/EntityPanel';
import Logo from '../components/Logo';
import PipelineVisualizer from '../components/PipelineVisualizer';
import ReasoningPanel from '../components/ReasoningPanel';
import ResourceMatchCard from '../components/ResourceMatchCard';
import TelegramLink from '../components/TelegramLink';
import UrgencyBadge from '../components/UrgencyBadge';
import usePageTitle from '../utils/usePageTitle';
import usePrefersReducedMotion from '../utils/usePrefersReducedMotion';
import {
    DESCRIPTOR,
    NLP_RESULTS_URL,
    PIPELINE_STEPS,
    REPO_URL,
    SECURITY_URL,
    SAMPLE_EXTRACTION,
    SAMPLE_MATCH,
    SAMPLE_MESSAGE,
    SAMPLE_URGENCY,
} from './landingContent';

/** The sticky top nav: compact, see-through, every way in. Below 768 px the links fold away. */
function MarketingNav() {
    const links = (
        <>
            <a href="#how" className="btn-ghost px-3">
                How it works
            </a>
            <a href="#limits" className="btn-ghost px-3">
                Limits
            </a>
            <Link to="/status" className="btn-ghost px-3">
                Check a report
            </Link>
            <Link to="/dashboard" className="btn-ghost px-3">
                Open the dashboard
            </Link>
        </>
    );
    return (
        <header className="sticky top-0 z-30 border-b border-line/60 bg-canvas/75 backdrop-blur">
            <nav aria-label="Main" className="mx-auto flex max-w-6xl items-center gap-1 px-4 py-1">
                <Logo />
                <div className="ml-auto hidden items-center gap-1 lg:flex">{links}</div>
                <Link to="/report" className="btn-primary ml-auto rounded-full px-5 lg:ml-2">
                    Report a need
                </Link>
                <details className="group relative lg:hidden">
                    <summary className="btn-ghost list-none px-3 [&::-webkit-details-marker]:hidden">
                        <Menu size={20} aria-hidden="true" />
                        <span className="sr-only">More links</span>
                    </summary>
                    <div className="absolute right-0 mt-2 flex w-56 flex-col rounded-xl border border-line bg-elevated p-2 [&>a]:justify-start">
                        {links}
                    </div>
                </details>
            </nav>
        </header>
    );
}

/** The product, framed and rising out of the hero: real components on the labelled sample. */
function ProductPreview() {
    return (
        <figure
            data-reveal
            className="mx-auto max-w-5xl rounded-3xl border border-line bg-surface/90 p-2 shadow-2xl shadow-canvas"
        >
            <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
                <span className="flex gap-1.5" aria-hidden="true">
                    <span className="h-2.5 w-2.5 rounded-full bg-line" />
                    <span className="h-2.5 w-2.5 rounded-full bg-line" />
                    <span className="h-2.5 w-2.5 rounded-full bg-line" />
                </span>
                <span className="chip border border-warning/30 bg-warning/10 text-warning">
                    Sample data
                </span>
            </div>
            <div className="grid gap-4 p-3 sm:p-5 lg:grid-cols-2">
                <div className="space-y-3">
                    <div className="flex flex-wrap items-center gap-2">
                        <UrgencyBadge level={SAMPLE_URGENCY.level} />
                        <span className="text-sm font-semibold text-fg">Food · 40 needed</span>
                    </div>
                    <p className="text-sm text-muted">“{SAMPLE_MESSAGE}”</p>
                    <EntityPanel extraction={SAMPLE_EXTRACTION} />
                </div>
                <div className="space-y-3">
                    <ReasoningPanel urgencyAnalysis={SAMPLE_URGENCY} />
                    <ResourceMatchCard match={SAMPLE_MATCH} requestId="sample" sample />
                </div>
            </div>
            <figcaption className="px-3 pb-2 text-xs text-muted">
                What a dispatcher sees for one report: sample data, as the pipeline scored it.
            </figcaption>
        </figure>
    );
}

/** How it works: the steps scroll by, the visual follows (sticky from 1280 px); or step through
 * it with its own buttons. No scroll hijacking, no autoplay. */
function HowItWorks() {
    const [active, setActive] = useState(0);
    const steps = useRef<(HTMLLIElement | null)[]>([]);
    const panel = useRef<HTMLDivElement>(null);
    const section = useRef<HTMLElement>(null);
    useEffect(() => {
        let frame = 0;
        // The current step is the one whose text is nearest the visual's middle: beside the steps
        // (sticky, from 1280 px) that is the panel's own middle; stacked below them, the
        // viewport's. Measured on scroll, once a frame; nothing moves the page.
        const update = () => {
            frame = 0;
            const box = section.current?.getBoundingClientRect();
            if (!box || box.bottom < 0 || box.top > window.innerHeight) return;
            const p = panel.current?.getBoundingClientRect();
            const first = steps.current[0]?.getBoundingClientRect();
            const beside = !!p && !!first && p.height > 0 && p.left >= first.right;
            const middle = beside ? p.top + p.height / 2 : window.innerHeight / 2;
            let nearest = 0;
            let best = Infinity;
            steps.current.forEach((el, i) => {
                const text = el?.querySelector('[data-step-text]')?.getBoundingClientRect();
                if (!text) return;
                const distance = Math.abs(text.top + text.height / 2 - middle);
                if (distance < best) [nearest, best] = [i, distance];
            });
            setActive(nearest);
        };
        const onScroll = () => {
            if (!frame) frame = requestAnimationFrame(update);
        };
        window.addEventListener('scroll', onScroll, { passive: true });
        window.addEventListener('resize', onScroll);
        return () => {
            window.removeEventListener('scroll', onScroll);
            window.removeEventListener('resize', onScroll);
            cancelAnimationFrame(frame);
        };
    }, []);

    return (
        <section
            ref={section}
            id="how"
            aria-labelledby="how-title"
            className="scroll-mt-16 py-16 sm:py-24"
        >
            <div className="mx-auto max-w-6xl px-4">
                <h2 id="how-title" data-reveal className="text-3xl font-bold text-fg">
                    How it works
                </h2>
                <p data-reveal className="mt-2 max-w-2xl text-muted">
                    From a message in someone's own words to stock on its way, with a person at each
                    decision.
                </p>
                <div className="mt-10 grid gap-8 xl:grid-cols-2 xl:gap-16">
                    <ol className="space-y-6 xl:space-y-0">
                        {PIPELINE_STEPS.map((step, i) => (
                            <li
                                key={step.short}
                                ref={(el) => {
                                    steps.current[i] = el;
                                }}
                                data-step={i}
                                data-reveal
                                className="flex gap-4 xl:min-h-[45vh] xl:items-center"
                            >
                                <span
                                    className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full border text-sm font-semibold tabular-nums ${
                                        i === active
                                            ? 'border-brand bg-brand text-canvas'
                                            : 'border-line text-muted'
                                    }`}
                                    aria-hidden="true"
                                >
                                    {i + 1}
                                </span>
                                <div data-step-text>
                                    <h3 className="text-lg font-semibold text-fg">{step.title}</h3>
                                    <p className="mt-1 max-w-prose text-muted">{step.text}</p>
                                </div>
                            </li>
                        ))}
                    </ol>
                    <div ref={panel} className="xl:sticky xl:top-24 xl:self-start">
                        <PipelineVisualizer active={active} onSelect={setActive} />
                    </div>
                </div>
            </div>
        </section>
    );
}

function Channels() {
    return (
        <section aria-labelledby="channels-title" className="border-t border-line py-16">
            <div className="mx-auto max-w-6xl px-4">
                <h2 id="channels-title" data-reveal className="text-3xl font-bold text-fg">
                    Three ways to report
                </h2>
                <ul className="mt-8 grid gap-4 md:grid-cols-3">
                    <li data-reveal className="card p-5">
                        <Globe size={20} aria-hidden="true" className="text-brand" />
                        <h3 className="mt-3 font-semibold text-fg">The web form</h3>
                        <p className="mt-1 text-sm text-muted">
                            Write what is needed and where, check what was understood, then send it.
                        </p>
                        <Link to="/report" className="link mt-3 inline-block text-sm">
                            Report a need
                        </Link>
                    </li>
                    <li data-reveal className="card p-5">
                        <Send size={20} aria-hidden="true" className="text-brand" />
                        <h3 className="mt-3 font-semibold text-fg">Telegram</h3>
                        <p className="mt-1 text-sm text-muted">
                            The same pipeline in a chat: the bot asks you to confirm, then replies
                            with a code and each update.
                        </p>
                        <TelegramLink className="mt-3" />
                    </li>
                    <li data-reveal className="card p-5">
                        <MessageCircle size={20} aria-hidden="true" className="text-brand" />
                        <h3 className="mt-3 font-semibold text-fg">WhatsApp</h3>
                        <p className="mt-1 text-sm text-muted">
                            It works the same way, but runs on Meta's test number, which only
                            answers phones registered as testers. So there is no public link.
                        </p>
                    </li>
                </ul>
            </div>
        </section>
    );
}

const LIMITS = [
    ['Mumbai only.', 'Places resolve against a table of Mumbai landmarks, then OpenStreetMap.'],
    [
        'Rules, not machine learning.',
        'Keyword rules, regular expressions and spaCy, measured once on a sealed test set.',
    ],
    [
        'People decide.',
        'The reporter confirms each report, and a dispatcher chooses every dispatch.',
    ],
    [
        'Reset once a day.',
        'All reports, dispatches and changes are wiped once a day. GitHub sometimes runs the schedule late, so the hour varies.',
    ],
    [
        'A free server.',
        'It sleeps after 15 idle minutes; waking it took about 36 s when measured on 11 December 2026.',
    ],
    ['Public passwords.', 'The demo accounts below are open to anyone, on purpose.'],
] as const;

function Limits() {
    return (
        <section
            id="limits"
            aria-labelledby="limits-title"
            className="scroll-mt-16 border-t border-line py-16"
        >
            <div className="mx-auto max-w-6xl px-4">
                <h2 id="limits-title" data-reveal className="text-3xl font-bold text-fg">
                    Limits
                </h2>
                <p data-reveal className="mt-2 max-w-2xl text-muted">
                    A portfolio demo, not a service. What it is today:
                </p>
                <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {LIMITS.map(([lead, text]) => (
                        <li key={lead} data-reveal className="card p-5 text-sm">
                            <p className="font-semibold text-fg">{lead}</p>
                            <p className="mt-1 text-muted">{text}</p>
                        </li>
                    ))}
                </ul>
                <p data-reveal className="mt-6 text-sm text-muted">
                    How well the rules do, measured and with their misses:{' '}
                    <a href={NLP_RESULTS_URL} className="link">
                        the NLP results in docs/nlp.md
                    </a>
                    .
                </p>
            </div>
        </section>
    );
}

export default function LandingPage() {
    usePageTitle('Clarity in crisis');
    const navigate = useNavigate();
    const reduce = usePrefersReducedMotion();
    const page = useRef<HTMLDivElement>(null);
    // The scroll reveal: only with an IntersectionObserver and without reduced motion; otherwise
    // everything is simply there.
    useEffect(() => {
        const root = page.current;
        if (reduce || typeof IntersectionObserver === 'undefined' || !root) return;
        const observer = new IntersectionObserver(
            (entries) => {
                for (const e of entries) {
                    if (e.isIntersecting) {
                        e.target.classList.add('revealed');
                        observer.unobserve(e.target);
                    }
                }
            },
            { rootMargin: '0px 0px -10% 0px' },
        );
        root.querySelectorAll('[data-reveal]').forEach((el) => observer.observe(el));
        root.classList.add('reveal-ready');
        return () => {
            observer.disconnect();
            root.classList.remove('reveal-ready');
        };
    }, [reduce]);

    return (
        <div ref={page}>
            <MarketingNav />
            <main id="main">
                <section aria-labelledby="hero-title" className="hero-atmosphere">
                    <div className="mx-auto max-w-3xl px-4 pb-24 pt-16 text-center sm:pb-32 sm:pt-24">
                        <h1
                            id="hero-title"
                            className="text-5xl font-bold tracking-tight text-fg sm:text-7xl"
                        >
                            Clarity in crisis.
                        </h1>
                        <p className="mt-4 text-lg font-semibold text-brand sm:text-2xl">
                            Connecting help. Coordinating hope.
                        </p>
                        <p className="mx-auto mt-6 max-w-2xl text-base text-muted sm:text-lg">
                            Messages from the web, Telegram and WhatsApp become a need, a place and
                            an urgency, which the reporter confirms; then a dispatcher sends the
                            nearest stock.
                        </p>
                        <div className="mt-8 flex flex-col items-stretch justify-center gap-3 sm:flex-row sm:items-center">
                            <Link to="/report" className="btn-primary rounded-full px-6 text-base">
                                Report a need <ArrowRight size={18} aria-hidden="true" />
                            </Link>
                            <Link
                                to="/dashboard"
                                className="btn rounded-full border border-line bg-surface px-6 text-base text-fg hover:bg-elevated"
                            >
                                Open the dashboard
                            </Link>
                            <Link to="/status" className="btn-ghost rounded-full px-6 text-base">
                                <Search size={18} aria-hidden="true" /> Check a report
                            </Link>
                        </div>
                        <p className="mt-6 text-sm font-medium text-fg">{EMERGENCY_LINE}</p>
                    </div>
                </section>

                <div className="relative z-10 -mt-16 px-4 sm:-mt-20">
                    <ProductPreview />
                </div>

                <HowItWorks />
                <Channels />
                <Limits />

                <section aria-labelledby="demo-title" className="border-t border-line py-16">
                    <div className="mx-auto max-w-2xl px-4 text-center">
                        <h2 id="demo-title" className="mb-2 text-2xl font-bold text-fg">
                            Try it with a demo account
                        </h2>
                        <p className="mb-6 text-muted">
                            A dispatcher works the queue; an admin also manages providers and
                            resources. Pick one to fill in the sign-in form.
                        </p>
                        <DemoAccounts
                            onPick={(account) => navigate('/login', { state: { demo: account } })}
                        />
                        <p className="mt-4 flex items-start justify-center gap-2 text-sm text-muted">
                            <Clock size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                            {SESSION_NOTICE}
                        </p>
                    </div>
                </section>
            </main>

            <footer className="border-t border-line bg-surface">
                <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-10 md:flex-row md:items-start md:justify-between">
                    <div>
                        <Logo />
                        <p className="mt-2 text-sm text-muted">{DESCRIPTOR}</p>
                    </div>
                    <nav aria-label="Footer">
                        <ul className="flex flex-col gap-1 text-sm sm:flex-row sm:gap-4">
                            <li>
                                <Link
                                    to="/status"
                                    className="link inline-flex min-h-11 items-center"
                                >
                                    Check a report
                                </Link>
                            </li>
                            <li>
                                <a
                                    href={REPO_URL}
                                    className="link inline-flex min-h-11 items-center gap-1"
                                >
                                    Source on GitHub <ExternalLink size={14} aria-hidden="true" />
                                </a>
                            </li>
                            <li>
                                <a
                                    href={SECURITY_URL}
                                    className="link inline-flex min-h-11 items-center gap-1"
                                >
                                    Report a vulnerability
                                    <ExternalLink size={14} aria-hidden="true" />
                                </a>
                            </li>
                        </ul>
                    </nav>
                </div>
            </footer>
        </div>
    );
}
