import { ChevronLeft, ChevronRight } from 'lucide-react';
import ChannelBadge from './ChannelBadge';
import EntityPanel from './EntityPanel';
import ReasoningPanel from './ReasoningPanel';
import ResourceMatchCard from './ResourceMatchCard';
import Timeline from './Timeline';
import UrgencyBadge from './UrgencyBadge';
import {
    PIPELINE_STEPS,
    SAMPLE_EXTRACTION,
    SAMPLE_MATCH,
    SAMPLE_MESSAGE,
    SAMPLE_URGENCY,
    sampleTimeline,
} from '../pages/landingContent';

/** One step's picture, built from the components the app itself uses, on sample data. */
function StepVisual({ step }: { step: number }) {
    switch (step) {
        case 0:
            return (
                <div className="space-y-3">
                    <blockquote className="rounded-lg border border-line bg-surface p-4 text-base text-fg">
                        “{SAMPLE_MESSAGE}”
                    </blockquote>
                    <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
                        From any of
                        <ChannelBadge channel="web" />
                        <ChannelBadge channel="telegram" />
                        <ChannelBadge channel="whatsapp" />
                    </p>
                </div>
            );
        case 1:
            return (
                <div className="space-y-3">
                    <EntityPanel extraction={SAMPLE_EXTRACTION} />
                    <p className="text-sm text-muted">
                        On the web form, the reporter answers “Yes, send it”, or corrects the need
                        or the place.
                    </p>
                </div>
            );
        case 2:
            return (
                <div className="space-y-3">
                    <UrgencyBadge level={SAMPLE_URGENCY.level} />
                    <ReasoningPanel urgencyAnalysis={SAMPLE_URGENCY} />
                </div>
            );
        case 3:
            return <ResourceMatchCard match={SAMPLE_MATCH} requestId="sample" sample />;
        default:
            return <Timeline entries={sampleTimeline()} empty="" />;
    }
}

/**
 * The pipeline, one step at a time, with its own controls: the landing page's scroll story moves
 * it, and so do these buttons. No autoplay: it changes only when the visitor scrolls or clicks.
 */
export default function PipelineVisualizer({
    active,
    onSelect,
}: {
    active: number;
    onSelect: (step: number) => void;
}) {
    const last = PIPELINE_STEPS.length - 1;
    return (
        <div className="rounded-3xl border border-line bg-surface/80 p-4 sm:p-6">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <span className="chip border border-warning/30 bg-warning/10 text-warning">
                    Sample data
                </span>
                <span className="text-xs tabular-nums text-muted">
                    Step {active + 1} of {PIPELINE_STEPS.length}
                </span>
            </div>
            <ol className="mb-4 grid grid-cols-5 gap-1" aria-label="Pipeline steps">
                {PIPELINE_STEPS.map((step, i) => (
                    <li key={step.short}>
                        <button
                            type="button"
                            onClick={() => onSelect(i)}
                            aria-current={i === active ? 'step' : undefined}
                            className={`flex min-h-11 w-full flex-col items-center justify-center rounded-lg px-1 text-xs font-medium transition-colors ${
                                i === active
                                    ? 'bg-brand text-canvas'
                                    : 'bg-elevated text-muted hover:text-fg'
                            }`}
                        >
                            <span className="tabular-nums">{i + 1}</span>
                            <span className="sr-only sm:not-sr-only">{step.short}</span>
                        </button>
                    </li>
                ))}
            </ol>
            <div className="min-h-64">
                <p className="mb-3 text-base font-semibold text-fg">
                    {PIPELINE_STEPS[active].title}
                </p>
                <StepVisual step={active} />
            </div>
            <div className="mt-4 flex justify-between gap-2">
                <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => onSelect(active - 1)}
                    disabled={active === 0}
                >
                    <ChevronLeft size={16} aria-hidden="true" /> Previous step
                </button>
                <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => onSelect(active + 1)}
                    disabled={active === last}
                >
                    Next step <ChevronRight size={16} aria-hidden="true" />
                </button>
            </div>
        </div>
    );
}
