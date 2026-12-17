import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { expect, test, vi } from 'vitest';
import { DEMO_ACCOUNTS } from '../auth/demoAccounts';
import LandingPage from './LandingPage';
import { DESCRIPTOR, NLP_RESULTS_URL, PIPELINE_STEPS } from './landingContent';

const renderLanding = () =>
    render(
        <MemoryRouter>
            <LandingPage />
        </MemoryRouter>,
    );

test('the landing page offers its ways in: report a need, open the dashboard, check a report', () => {
    renderLanding();
    const hero = screen.getByRole('heading', { level: 1 }).closest('section')!;
    expect(within(hero).getByRole('link', { name: /Report a need/ })).toHaveAttribute(
        'href',
        '/report',
    );
    expect(within(hero).getByRole('link', { name: 'Open the dashboard' })).toHaveAttribute(
        'href',
        '/dashboard',
    );
    expect(within(hero).getByRole('link', { name: /Check a report/ })).toHaveAttribute(
        'href',
        '/status',
    );
    const bot = screen.getByRole('link', { name: '@samarthansathi_bot' });
    expect(bot).toHaveAttribute('href', 'https://t.me/samarthansathi_bot');
    expect(bot.closest('p')).toHaveTextContent('Report on Telegram: @samarthansathi_bot');
    expect(bot).toHaveAttribute('rel', 'noopener noreferrer');
});

test('the brand lines, the plain sentence and the 112 line', () => {
    renderLanding();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Clarity in crisis.');
    expect(screen.getByText('Connecting help. Coordinating hope.')).toBeInTheDocument();
    expect(screen.getByText(/Messages from the web and Telegram become/)).toBeInTheDocument();
    expect(
        screen.getByText('Public demo, not monitored. In an emergency in India, call 112.'),
    ).toBeInTheDocument();
    expect(screen.getByText(DESCRIPTOR)).toBeInTheDocument();
});

test('Check a report is in the nav, the hero and the footer', () => {
    renderLanding();
    for (const landmark of [
        screen.getByRole('navigation', { name: 'Main' }),
        screen.getByRole('heading', { level: 1 }).closest('section')!,
        screen.getByRole('navigation', { name: 'Footer' }),
    ]) {
        // The nav holds its links twice: inline from 1024 px, in the menu below (CSS shows one).
        expect(
            within(landmark).getAllByRole('link', { name: /Check a report/ })[0],
        ).toHaveAttribute('href', '/status');
    }
});

test('the nav: how it works, limits, report a need and the dashboard', () => {
    renderLanding();
    const nav = within(screen.getByRole('navigation', { name: 'Main' }));
    expect(nav.getAllByRole('link', { name: 'How it works' })[0]).toHaveAttribute('href', '#how');
    expect(nav.getAllByRole('link', { name: 'Limits' })[0]).toHaveAttribute('href', '#limits');
    expect(nav.getByRole('link', { name: 'Report a need' })).toHaveAttribute('href', '/report');
    expect(nav.getAllByRole('link', { name: 'Open the dashboard' })[0]).toHaveAttribute(
        'href',
        '/dashboard',
    );
});

test('the footer: the repo and how to report a vulnerability', () => {
    renderLanding();
    const footer = within(screen.getByRole('navigation', { name: 'Footer' }));
    expect(footer.getByRole('link', { name: /GitHub/ })).toHaveAttribute(
        'href',
        'https://github.com/krishcodes-dev/SamarthanSathi',
    );
    expect(footer.getByRole('link', { name: /Report a vulnerability/ })).toHaveAttribute(
        'href',
        'https://github.com/krishcodes-dev/SamarthanSathi/blob/main/SECURITY.md',
    );
});

test('the sample product preview and the pipeline are labelled as sample data', () => {
    renderLanding();
    expect(screen.getAllByText('Sample data')).toHaveLength(2);
    // No dispatch button and no match score in a sample.
    expect(screen.queryByRole('button', { name: /^Dispatch/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/% match/)).not.toBeInTheDocument();
});

test('Limits says what it is and links to the measured NLP results', () => {
    renderLanding();
    const limits = within(screen.getByRole('heading', { name: 'Limits' }).closest('section')!);
    for (const lead of ['Mumbai only.', 'People decide.', 'Reset once a day.', 'Public passwords.'])
        expect(limits.getByText(lead)).toBeInTheDocument();
    expect(limits.getByText(/about 36 s when measured/)).toBeInTheDocument();
    expect(limits.getByRole('link', { name: /NLP results/ })).toHaveAttribute(
        'href',
        NLP_RESULTS_URL,
    );
});

test('WhatsApp is described truthfully, and only web and Telegram are offered as ways to report', () => {
    renderLanding();
    expect(screen.getByRole('heading', { name: 'Ways to report' })).toBeInTheDocument();
    expect(
        screen.getByText(
            "Built and tested on Meta's test number. It isn't open to the public, so there is no link.",
        ),
    ).toBeInTheDocument();
    // Its own card's heading is the only place the page names WhatsApp.
    expect(screen.getAllByText(/WhatsApp/)).toEqual([
        screen.getByRole('heading', { name: 'WhatsApp' }),
    ]);
    expect(screen.queryByRole('link', { name: /WhatsApp/ })).not.toBeInTheDocument();
    expect(document.querySelector('a[href*="wa.me"]')).toBeNull();
});

test('the pipeline steps by its own buttons, and never by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    renderLanding();
    const steps = within(screen.getByRole('list', { name: 'Pipeline steps' }));
    const current = () => steps.getByRole('button', { current: 'step' });
    expect(current()).toHaveTextContent(PIPELINE_STEPS[0].short);
    vi.advanceTimersByTime(30_000); // no autoplay
    expect(current()).toHaveTextContent(PIPELINE_STEPS[0].short);
    expect(screen.getByRole('button', { name: /Previous step/ })).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: /Next step/ }));
    expect(current()).toHaveTextContent(PIPELINE_STEPS[1].short);
    await userEvent.click(steps.getByRole('button', { name: /Dispatch/ }));
    expect(current()).toHaveTextContent(PIPELINE_STEPS[4].short);
    expect(screen.getByText('Dispatched 40 units from Food Distribution Center Dharavi'));
    expect(screen.getByRole('button', { name: /Next step/ })).toBeDisabled();
    vi.useRealTimers();
});

test('with reduced motion asked for, nothing waits to be revealed', () => {
    const observe = vi.fn();
    vi.stubGlobal(
        'IntersectionObserver',
        class {
            observe = observe;
            unobserve() {}
            disconnect() {}
        },
    );
    vi.stubGlobal(
        'matchMedia',
        (query: string) =>
            ({
                matches: query === '(prefers-reduced-motion: reduce)',
                addEventListener: () => {},
                removeEventListener: () => {},
            }) as unknown as MediaQueryList,
    );
    const { container } = renderLanding();
    expect(container.querySelector('.reveal-ready')).toBeNull();
});

test('without reduced motion, sections rise into view as they are reached', () => {
    vi.stubGlobal(
        'IntersectionObserver',
        class {
            observe() {}
            unobserve() {}
            disconnect() {}
        },
    );
    const { container } = renderLanding();
    expect(container.querySelector('.reveal-ready')).not.toBeNull();
});

test.each([
    '99.9%',
    'Uptime',
    'Low Latency',
    'milliseconds',
    'Explanable',
    'SMS',
    'trained',
    'Zero latency',
    'PostGIS',
    'accuracy',
    'response time',
    'lives saved',
    'Every second matters',
])('the landing page makes no claim it can not back: %s', (phrase) => {
    const { container } = renderLanding();
    expect(container).not.toHaveTextContent(phrase);
});

test('the rules engine is never called AI', () => {
    const { container } = renderLanding();
    expect(container.textContent).not.toMatch(/\bAI\b|artificial intelligence/i);
});

test('each demo account says in one line what its role can do', () => {
    renderLanding();
    for (const account of DEMO_ACCOUNTS) expect(screen.getByText(account.can)).toBeInTheDocument();
    expect(DEMO_ACCOUNTS.find((a) => a.role === 'admin')?.can).toMatch(/audit log/);
});

test('the sample reasons show without the leading emoji the rules put on them', () => {
    renderLanding();
    expect(screen.getAllByText('Final urgency score: 90/100').length).toBeGreaterThan(0);
    expect(document.body).not.toHaveTextContent(/[🎯⚠📦📍]/u);
});

test('how it works: the visual follows the step whose text is nearest the panel’s middle', async () => {
    renderLanding();
    const rect = (top: number, height: number, left = 0, width = 500) =>
        ({ top, height, bottom: top + height, left, right: left + width, width }) as DOMRect;
    const section = document.getElementById('how')!;
    vi.spyOn(section, 'getBoundingClientRect').mockReturnValue(rect(-500, 3000));
    // The panel sits beside the steps, sticky: its middle is at 96 + 300 = 396 px.
    const panel = section.querySelector<HTMLElement>('.xl\\:sticky')!;
    vi.spyOn(panel, 'getBoundingClientRect').mockReturnValue(rect(96, 600, 700));
    // Each step's text, 400 px apart: step 2 (index 1) at 150, step 3 at 430, step 4 at 830.
    const texts = [...section.querySelectorAll<HTMLElement>('[data-step-text]')];
    const tops = [-250, 150, 430, 830, 1230];
    texts.forEach((el, i) =>
        vi.spyOn(el, 'getBoundingClientRect').mockReturnValue(rect(tops[i], 60)),
    );
    vi.spyOn(texts[0].parentElement!, 'getBoundingClientRect').mockReturnValue(rect(-300, 300));

    const steps = within(screen.getByRole('list', { name: 'Pipeline steps' }));
    fireEvent.scroll(window);
    // 430 + 30 = 460 is 64 px from 396; 150 + 30 = 180 is 216 px away: the third step.
    await waitFor(() =>
        expect(steps.getByRole('button', { current: 'step' })).toHaveTextContent(
            PIPELINE_STEPS[2].short,
        ),
    );
});

// Only the web form previews and asks; a chat report is stored at once and answered with a code.
// And spaCy's trained model helps find places, so the page never says "no machine learning".
test('only the web form asks the reporter to confirm; the rules are "mostly", not "not machine learning"', () => {
    const { container } = renderLanding();
    const text = container.textContent ?? '';
    expect(text).not.toMatch(/bot asks you to confirm|reporter confirms|not machine learning/i);
    for (const confirm of text.match(/[^.]*\bconfirm[^.]*\./gi) ?? [])
        expect(confirm).toMatch(/web form/i); // any mention of confirming is the web form's
    expect(
        screen.getByText(/send one message, get a code back, then each update/),
    ).toBeInTheDocument();
    expect(screen.getByText('Mostly rules.')).toBeInTheDocument();
    expect(PIPELINE_STEPS[1].text).toMatch(/A chat report goes straight to the queue\.$/);
});
