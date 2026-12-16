import type { EntityExtraction, ResourceMatch, UrgencyAnalysis } from '../api/client';
import type { TimelineEntry } from '../utils/events';

export const REPO_URL = 'https://github.com/krishcodes-dev/SamarthanSathi';
export const NLP_RESULTS_URL = `${REPO_URL}/blob/main/docs/nlp.md#final-test-set-score`;
export const SECURITY_URL = `${REPO_URL}/blob/main/SECURITY.md`;
export const DESCRIPTOR = 'Crisis-request triage and dispatch for Mumbai · public demo';

// The landing page's sample, labelled "Sample data" wherever it shows. Not invented: on
// 2026-12-15 this message went through the local API's preview and matches, against the seeded
// demo resources, and these are its outputs (the match is the third-ranked one, picked because
// its provider name is generic). No contact details, as in every public view.
export const SAMPLE_MESSAGE =
    'Need 40 food packets for families sheltering at Kurla station, the water is rising';

export const SAMPLE_EXTRACTION: Partial<EntityExtraction> = {
    need_type: 'food',
    quantity: 40,
    location: 'Kurla Station',
    latitude: 19.0661,
    longitude: 72.879,
};

export const SAMPLE_URGENCY: Partial<UrgencyAnalysis> = {
    level: 'U1 - Critical',
    score: 90,
    reasoning: [
        '🎯 Final urgency score: 90/100',
        "⚠️  Life-threatening keyword: 'rising' (+70)",
        '📦 Need type: food (+20)',
    ],
    flags: ['Missing contact information'],
};

export const SAMPLE_MATCH: ResourceMatch = {
    resource_id: 'sample',
    provider_id: 'sample',
    provider_name: 'Food Distribution Center Dharavi',
    resource_type: 'food',
    location_name: 'Dharavi',
    availability: 'available',
    quantity_available: 1500,
    distance_km: 5.04,
    match_score: 0.8,
    fulfillment_ratio: 1,
    is_partial_fulfillment: false,
    reasoning: [
        '📍 Distance: 5.0km (Score: 74, Weight: 80%)',
        '📦 Capacity: Available: 1500 (Full) (Score: 100, Weight: 20%)',
    ],
};

/** The audit trail a dispatch of all 40 leaves, newest first, as a request page words it. */
export function sampleTimeline(now = Date.now()): TimelineEntry[] {
    const minutesAgo = (m: number) => new Date(now - m * 60_000).toISOString();
    return [
        { id: 2, at: minutesAgo(1), text: 'Marked fulfilled automatically after a dispatch' },
        {
            id: 1,
            at: minutesAgo(1),
            text: 'Dispatched 40 units from Food Distribution Center Dharavi',
            actor: 'dispatcher@samarthansathi.demo',
        },
    ];
}

/** How it works, one step per part of the pipeline: the story's text, and the visual's tabs. */
export const PIPELINE_STEPS = [
    {
        short: 'Message',
        title: 'A message comes in',
        text: "From the web form, Telegram or WhatsApp, in the reporter's own words.",
    },
    {
        short: 'Fields',
        title: 'The need, the quantity and the place are picked out',
        text: 'Keyword rules do most of the work, spaCy helps find place names, and places resolve against Mumbai landmarks. On the web form, the reporter checks the result before anything is stored. A chat report goes straight to the queue.',
    },
    {
        short: 'Urgency',
        title: 'Urgency, with its reasons',
        text: 'Rules score it from U1 Critical to U5 Minimal and list every reason, so a dispatcher can see why, and disagree.',
    },
    {
        short: 'Resources',
        title: 'Ranked resources',
        text: 'Stock of the same type, ranked by distance and quantity, weighted by urgency. The ranking suggests; it never sends anything.',
    },
    {
        short: 'Dispatch',
        title: 'A dispatcher decides, and it is on the record',
        text: "A dispatcher picks the stock and the units. The resource's row is locked while it's taken, so two dispatchers can't send the same units, and every change joins the request's audit trail.",
    },
] as const;
