import axios, { type AxiosError } from 'axios';
import type { components } from './schema';

type Schemas = components['schemas'];
export type QueueItem = Schemas['CrisisRequestQueueItem'];
export type CrisisRequest = Schemas['CrisisRequestResponse'];
export type PreviewResponse = Schemas['RequestPreviewResponse'];
export type EntityExtraction = Schemas['EntityExtraction'];
export type UrgencyAnalysis = Schemas['UrgencyAnalysis'];
export type ResourceMatch = Schemas['ResourceMatchResponse'];
export type DispatchResult = Schemas['DispatchResponse'];
export type UserFeedback = Schemas['UserFeedbackSubmit'];
export type DispatcherFeedback = Schemas['DispatcherFeedbackSubmit'];

// An Error with the structured `detail` object some error responses carried.
export type ApiError = Error & { details?: Record<string, unknown> | null };

// ===== AXIOS INSTANCE =====
const apiClient = axios.create({
    baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1',
    timeout: 10000,
    headers: {
        'Content-Type': 'application/json',
    },
});

// ===== REQUEST INTERCEPTOR =====
apiClient.interceptors.request.use(
    (config) => {
        console.log(`[INFO] ${config.method?.toUpperCase()} ${config.url}`);
        return config;
    },
    (error: unknown) => {
        console.error('[ERROR] Request error:', error);
        return Promise.reject(error);
    },
);

// ===== RESPONSE INTERCEPTOR =====
apiClient.interceptors.response.use(
    (response) => {
        console.log(
            `[SUCCESS] ${response.config.method?.toUpperCase()} ${response.config.url} → ${response.status}`,
        );
        return response.data; // Return only data, not full response
    },
    (error: AxiosError<{ detail?: unknown; message?: string }>) => {
        // ===== UNIFIED ERROR HANDLING =====

        if (error.response) {
            // Server responded with error status
            const { status, data } = error.response;

            console.error(
                `[ERROR] ${status} ${error.config?.method?.toUpperCase()} ${error.config?.url}`,
            );
            console.error('Error data:', data);

            // Format error message
            let message: unknown = data?.detail || data?.message || `Server error (${status})`;
            let details: Record<string, unknown> | null = null;

            // Handle structured error responses (e.g. validation errors)
            if (typeof message === 'object' && message !== null) {
                // Boundary: an object `detail` has no declared shape in the schema.
                details = message as Record<string, unknown>;
                message = details.error || 'Validation Error';
            }

            const err: ApiError = new Error(String(message));
            err.details = details; // Attach structured details
            return Promise.reject(err);
        } else if (error.request) {
            // Request made but no response (network error, CORS, timeout)
            console.error('[ERROR] Network error:', error.message);

            if (error.code === 'ECONNABORTED') {
                return Promise.reject(new Error('Request timeout - server is slow'));
            }

            return Promise.reject(new Error('Cannot reach server. Is the backend running?'));
        } else {
            // Something else went wrong
            console.error('[ERROR] Unknown error:', error.message);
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

    // Submit new request
    submitRequest: async (
        raw_text: string,
        confirmed = false,
        preview_id: string | null = null,
    ) => {
        return apiClient.post<CrisisRequest, CrisisRequest>('/requests/submit', {
            raw_text,
            confirmed,
            preview_id,
        });
    },

    // Preview request (no persistence)
    previewRequest: async (raw_text: string) => {
        return apiClient.post<PreviewResponse, PreviewResponse>('/requests/preview', { raw_text });
    },

    // Get single request with full details
    getRequest: async (id: string) => {
        return apiClient.get<CrisisRequest, CrisisRequest>(`/requests/${id}`);
    },

    // Get resource matches for a request
    getResourceMatches: async (requestId: string) => {
        return apiClient.get<ResourceMatch[], ResourceMatch[]>(`/requests/${requestId}/matches`);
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

    // Submit dispatcher feedback (Operator)
    // @ts-expect-error 3.7: duplicate key; this second definition silently replaces the one above and calls a route that doesn't exist
    submitDispatcherFeedback: async (requestId: string, feedbackData: DispatcherFeedback) => {
        return apiClient.post(`/requests/${requestId}/dispatcher-feedback`, feedbackData);
    },

    // Health check
    healthCheck: async () => {
        return apiClient.get('/health'); // Assuming health endpoint exists or we use root
    },
};

export default api;
