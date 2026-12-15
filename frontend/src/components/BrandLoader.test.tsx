import { render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import css from '../index.css?raw';
import BrandLoader from './BrandLoader';
import WakingNotice from './WakingNotice';

const reducedMotion = (reduce: boolean) =>
    vi.stubGlobal(
        'matchMedia',
        (query: string) =>
            ({
                matches: reduce && query === '(prefers-reduced-motion: reduce)',
                addEventListener: () => {},
                removeEventListener: () => {},
            }) as unknown as MediaQueryList,
    );

const halves = () => [...screen.getByTestId('brand-loader').querySelectorAll('path')];

test('the two halves animate by default', () => {
    reducedMotion(false);
    render(<BrandLoader />);
    expect(
        halves().map(
            (p) => p.classList.contains('loader-top') || p.classList.contains('loader-body'),
        ),
    ).toEqual([true, true]);
});

test('with reduced motion asked for, the mark is still', () => {
    reducedMotion(true);
    render(<BrandLoader />);
    for (const p of halves()) {
        expect(p).not.toHaveClass('loader-top');
        expect(p).not.toHaveClass('loader-body');
    }
});

test('the stylesheet stops every animation under reduced motion, the keyframes included', () => {
    const rule = css.slice(css.indexOf('@media (prefers-reduced-motion: reduce)'));
    expect(rule).toMatch(/animation: none !important/);
    expect(css).toMatch(/@keyframes loader-top/);
});

test('the loader is decoration beside text: what is happening and what was observed', () => {
    render(<WakingNotice then="The queue loads as soon as it answers." />);
    const status = screen.getByRole('status');
    expect(status).toHaveTextContent('Waking the server…');
    expect(status).toHaveTextContent(/about 36 s when measured on 11 December 2026/);
    expect(screen.getByTestId('brand-loader')).toHaveAttribute('aria-hidden', 'true');
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
});
