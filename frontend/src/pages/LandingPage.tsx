import TelegramLink from '../components/TelegramLink';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Clock, Lock, MapPin, ShieldCheck, Zap } from 'lucide-react';
import { SESSION_NOTICE } from '../auth/demoAccounts';
import DemoAccounts from '../components/DemoAccounts';
import PipelineVisualizer from '../components/PipelineVisualizer';
import useSession from '../store/useSession';
import usePageTitle from '../utils/usePageTitle';

const FEATURES = [
    {
        title: 'Mumbai locations',
        text: 'Keyword rules and spaCy pick out the need, quantity, place and phone number. Places resolve against a table of Mumbai landmarks, then OpenStreetMap.',
    },
    {
        title: 'Explained scores',
        text: 'Every urgency score comes with the reasons behind it, so a dispatcher can see why a request was marked critical.',
    },
    {
        title: 'Safe dispatch',
        text: "Resources are ranked by distance and stock, weighted by urgency. A dispatch locks the resource's row, so two dispatchers can't hand out the same units.",
    },
];

export default function LandingPage() {
    usePageTitle('Crisis request triage for Mumbai');
    const navigate = useNavigate();
    const signedIn = useSession((s) => s.user !== null);
    return (
        <div className="bg-white">
            <header className="border-b border-gray-100">
                <nav className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
                    <span className="flex items-center gap-2 text-lg font-semibold">
                        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gray-900 text-white">
                            <Zap size={18} aria-hidden="true" />
                        </span>
                        SamarthanSathi
                    </span>
                    <Link to={signedIn ? '/dashboard' : '/login'} className="btn-secondary">
                        {signedIn ? 'Dashboard' : 'Sign in'}
                    </Link>
                </nav>
            </header>

            <main>
                <section className="mx-auto max-w-3xl px-4 py-16 text-center sm:py-24">
                    <p className="chip mb-6 bg-blue-50 text-blue-800">
                        Crisis request triage for Mumbai
                    </p>
                    <h1 className="text-4xl font-bold tracking-tight text-gray-900 sm:text-5xl">
                        From an SOS message to help on its way
                    </h1>
                    <p className="mx-auto mt-6 max-w-2xl text-lg text-gray-600">
                        SamarthanSathi reads free-text crisis messages, scores how urgent each one
                        is, and ranks the nearest supplies so a dispatcher can send them.
                    </p>
                    <div className="mt-10 flex flex-col justify-center gap-3 sm:flex-row">
                        <Link to="/report" className="btn-primary px-6 text-base">
                            Report a need <ArrowRight size={18} aria-hidden="true" />
                        </Link>
                        <Link to="/dashboard" className="btn-secondary px-6 text-base">
                            Open the dispatcher dashboard
                        </Link>
                    </div>
                    <p className="mt-4 text-sm text-gray-600">
                        Sent a report already?{' '}
                        <Link to="/status" className="font-medium text-blue-700 underline">
                            Check a report
                        </Link>
                    </p>
                    <TelegramLink className="mt-2 justify-center" />
                </section>

                <section aria-labelledby="demo-title" className="pb-16">
                    <div className="mx-auto max-w-2xl px-4 text-center">
                        <h2 id="demo-title" className="mb-2 text-2xl font-semibold">
                            Try it with a demo account
                        </h2>
                        <p className="mb-6 text-gray-600">
                            A dispatcher works the queue; an admin also manages providers and
                            resources. Pick one to fill in the sign-in form.
                        </p>
                        <DemoAccounts
                            onPick={(account) => navigate('/login', { state: { demo: account } })}
                        />
                        <p className="mt-4 flex items-start justify-center gap-2 text-sm text-gray-600">
                            <Clock size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                            {SESSION_NOTICE}
                        </p>
                    </div>
                </section>

                <section aria-labelledby="how-title" className="bg-gray-50 py-16">
                    <div className="mx-auto max-w-5xl px-4">
                        <h2 id="how-title" className="mb-2 text-center text-2xl font-semibold">
                            How it works
                        </h2>
                        <p className="mx-auto mb-12 max-w-xl text-center text-gray-600">
                            From a free-text message to a ranked list of nearby resources and a
                            dispatch.
                        </p>
                        <div className="mb-12">
                            <PipelineVisualizer />
                        </div>
                        <div className="grid gap-4 md:grid-cols-3">
                            {FEATURES.map((f) => (
                                <div key={f.title} className="card p-5">
                                    <h3 className="mb-2 font-semibold text-gray-900">{f.title}</h3>
                                    <p className="text-sm text-gray-600">{f.text}</p>
                                </div>
                            ))}
                        </div>
                    </div>
                </section>

                <section aria-labelledby="today-title" className="py-16">
                    <div className="mx-auto max-w-3xl px-4 text-center">
                        <h2 id="today-title" className="mb-6 text-2xl font-semibold">
                            What it is today
                        </h2>
                        <ul className="flex flex-col items-center justify-center gap-4 text-gray-700 sm:flex-row sm:gap-10">
                            <li className="flex items-center gap-2">
                                <ShieldCheck size={18} aria-hidden="true" /> Rule-based, explainable
                                scores
                            </li>
                            <li className="flex items-center gap-2">
                                <MapPin size={18} aria-hidden="true" /> Mumbai only
                            </li>
                            <li className="flex items-center gap-2">
                                <Lock size={18} aria-hidden="true" /> Row-locked dispatch
                            </li>
                        </ul>
                    </div>
                </section>
            </main>
        </div>
    );
}
