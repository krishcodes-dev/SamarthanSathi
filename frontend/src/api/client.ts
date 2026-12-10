import axios, { type AxiosError } from 'axios';
import type { components } from './schema';

type Schemas = components['schemas'];
export type QueueItem = Schemas['CrisisRequestQueueItem'];
export type CrisisRequest = Schemas['CrisisRequestResponse'];
export type PreviewResponse = Schemas['RequestPreviewResponse'];
export type EntityExtraction = Schemas['EntityExtraction'];
export type UrgencyAnalysis = Schemas['UrgencyAnalysis'];
export type ResourceMatch = Schemas['ResourceMatchResponse'];
export type RequestMatches = Schemas['RequestMatchesResponse'];
export type RequestStatus = Schemas['RequestStatus'];
export type DispatchResult = Schemas['DispatchResponse'];
export type UserFeedback = Schemas['UserFeedbackSubmit'];
export type DispatcherFeedback = Schemas['DispatcherFeedbackSubmit'];
export type SubmitCorrections = Schemas['SubmitCorrections'];
export type ResourceType = Schemas['ResourceType'];

// ===== AXIOS INSTANCE =====
export const apiClient = axios.create({
    baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1',
    // The demo's free server sleeps when idle; a request that arrives meanwhile waits while it
    // wakes, which takes about a minute (docs/deploy.md §9). Long enough for that, not forever.
    timeout: 90_000,
    headers: {
        'Content-Type': 'application/json',
    },
});

// ===== RESPONSE INTERCEPTOR =====
apiClient.interceptors.response.use(
    (response) => response.data, // Return only data, not full response
    (error: AxiosError<{ detail?: string | { msg: string }[] }>) => {
        // ===== UNIFIED ERROR HANDLING =====

        if (error.response) {
            // Server responded with error status
            const { status, data } = error.response;

            // Every app error is {"detail": "<message>"} (ADR 0014); a 422 lists one per field.
            const detail = data?.detail;
            const message =
                typeof detail === 'string'
                    ? detail
                    : Array.isArray(detail)
                      ? detail.map((e) => e.msg).join('; ')
                      : `Server error (${status})`;
            return Promise.reject(new Error(message));
        } else if (error.request) {
            // Request made but no response (network error, CORS, timeout)
            if (error.code === 'ECONNABORTED') {
                return Promise.reject(new Error('Request timeout - server is slow'));
            }

            return Promise.reject(new Error('Cannot reach server. Is the backend running?'));
        } else {
            // Something else went wrong
            return Promise.reject(new Error(error.message));
        }
    },
);

// ===== API METHODS =====
// The response interceptor returns `response.data`, so each call's result type is the body (the
// second type argument), not an AxiosResponse.

const api = {
    // Get request queue
    getQueue: async (limit = 50) => {
        return apiClient.get<QueueItem[], QueueItem[]>('/requests/queue', { params: { limit } });
    },

    // Submit new request, with the reporter's corrections to the preview if any
    submitRequest: async (raw_text: string, corrections?: SubmitCorrections) => {
        return apiClient.post<CrisisRequest, CrisisRequest>('/requests/submit', {
            raw_text,
            corrections,
        });
    },

    // Preview request (no persistence)
    previewRequest: async (raw_text: string) => {
        return apiClient.post<PreviewResponse, PreviewResponse>('/requests/preview', { raw_text });
    },

    // Matches for a request's remaining need, with its requested, fulfilled and remaining units
    getResourceMatches: async (requestId: string) => {
        return apiClient.get<RequestMatches, RequestMatches>(`/requests/${requestId}/matches`);
    },

    // Dispatch resource
    dispatchResource: async (requestId: string, resourceId: string, quantity: number) => {
        return apiClient.post<DispatchResult, DispatchResult>(
            `/requests/${requestId}/dispatch/${resourceId}`,
            null,
            { params: { quantity } },
        );
    },

    // Submit user confirmation/correction (Reporter)
    submitUserFeedback: async (feedbackData: UserFeedback) => {
        return apiClient.post('/feedback/user', feedbackData);
    },

    // Submit dispatcher performance ratings (Operator)
    submitDispatcherFeedback: async (feedbackData: DispatcherFeedback) => {
        return apiClient.post('/feedback/dispatcher', feedbackData);
    },

    // Health check: served at the server root (/health), not under the API prefix
    healthCheck: async (timeout?: number) => {
        const base = new URL(apiClient.defaults.baseURL ?? '/', window.location.href);
        return apiClient.get(new URL('/health', base).href, { timeout });
    },
};

export default api;
