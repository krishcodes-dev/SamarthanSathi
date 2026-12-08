import type { QueueItem, ResourceMatch } from '../api/client';

export const REQUEST_ID = '11111111-1111-1111-1111-111111111111';
export const RESOURCE_ID = '22222222-2222-2222-2222-222222222222';

export function queueItem(extraction: Record<string, unknown> = {}): QueueItem {
    return {
        id: REQUEST_ID,
        raw_text: 'Medical emergency at Bandra Station',
        created_at: '2026-12-09T10:00:00Z',
        status: 'new',
        request_status: 'new',
        dispatched_quantity: 0,
        urgency_score: 90,
        urgency_level: 'U1 - Critical',
        need_type: 'medical',
        extraction: { need_type: 'medical', location: 'Bandra Station', ...extraction },
        urgency_analysis: { score: 90, level: 'U1 - Critical', reasoning: [], confidence: 1 },
    };
}

export function match(quantityAvailable = 5): ResourceMatch {
    return {
        resource_id: RESOURCE_ID,
        provider_name: 'Lilavati Hospital',
        resource_type: 'medical',
        quantity_available: quantityAvailable,
        location_name: 'Bandra West',
        distance_km: 1.4,
        match_score: 0.94,
        is_partial_fulfillment: false,
        fulfillment_ratio: 1,
        reasoning: [],
    };
}
