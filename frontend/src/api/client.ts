import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios';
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
export type DispatchLogItem = Schemas['DispatchLogItem'];
export type AuditEvent = Schemas['AuditEventItem'];
export type AuditLogItem = Schemas['AuditLogItem'];
export type AuditEntityType = AuditLogItem['entity_type'];
export type ResourceDispatch = Schemas['ResourceDispatchItem'];
export type StatusChange = Schemas['StatusChange'];
export type Provider = Schemas['ProviderResponse'];
export type Resource = Schemas['ResourceResponse'];
export type ResourceCreate = Schemas['ResourceCreate'];
export type ResourceUpdate = Schemas['ResourceUpdate'];
export type Availability = Resource['availability'];
export type User = Schemas['UserInfo'];
export type Role = User['role'];
export type Session = Schemas['TokenResponse'];
export type StatusLookup = Schemas['StatusLookupResponse'];
export type Channel = Schemas['Channel'];
export type OutboundMessage = Schemas['OutboundMessageItem'];
export type MessageKind = OutboundMessage['kind'];

/** An API failure: the server's message, and its HTTP status when it answered. */
export class ApiError extends Error {
    readonly status: number | undefined;
    constructor(message: string, status?: number) {
        super(message);
        this.status = status;
    }
}

// ===== SESSION =====
// The access token lives only in this variable: never in localStorage, where any script on the
// page could read it. A reload loses it, and the app gets a new one from the refresh cookie.
let accessToken: string | null = null;
export const setAccessToken = (token: string | null) => {
    accessToken = token;
};

// Called on a 401: tries to refresh the session; true if there is a new token to retry with.
let onUnauthorized: (() => Promise<boolean>) | null = null;
export const setUnauthorizedHandler = (handler: (() => Promise<boolean>) | null) => {
    onUnauthorized = handler;
};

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

apiClient.interceptors.request.use((config) => {
    if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`;
    return config;
});

type Retryable = InternalAxiosRequestConfig & { retried?: boolean };

// ===== RESPONSE INTERCEPTOR =====
apiClient.interceptors.response.use(
    (response) => response.data, // Return only data, not full response
    async (error: AxiosError<{ detail?: string | { msg: string }[] }>) => {
        // A 401 on an ordinary call: the access token expired. Refresh once and retry once; the
        // auth routes themselves are never retried.
        const config = error.config as Retryable | undefined;
        if (
            error.response?.status === 401 &&
            config &&
            !config.retried &&
            !config.url?.startsWith('/auth/') &&
            onUnauthorized
        ) {
            config.retried = true;
            if (await onUnauthorized()) return apiClient(config);
        }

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
            return Promise.reject(new ApiError(message, status));
        } else if (error.request) {
            // Request made but no response (network error, CORS, timeout)
            if (error.code === 'ECONNABORTED') {
                return Promise.reject(new ApiError('Request timeout - server is slow'));
            }

            return Promise.reject(new ApiError('Cannot reach server. Is the backend running?'));
        } else {
            // Something else went wrong
            return Promise.reject(new ApiError(error.message));
        }
    },
);

// ===== API METHODS =====
// The response interceptor returns `response.data`, so each call's result type is the body (the
// second type argument), not an AxiosResponse.

const api = {
    // ----- sign-in (ADR 0027): the refresh token is an HttpOnly cookie on /auth only -----
    login: async (email: string, password: string) => {
        return apiClient.post<Session, Session>(
            '/auth/login',
            { email, password },
            { withCredentials: true },
        );
    },
    refresh: async (timeout?: number) => {
        return apiClient.post<Session, Session>('/auth/refresh', null, {
            withCredentials: true,
            timeout,
        });
    },
    logout: async () => {
        return apiClient.post('/auth/logout', null, { withCredentials: true });
    },

    // ----- live updates (ADR 0028) -----
    // fetch, not axios: the body is read as it arrives. The token goes in the header, never the
    // URL (the server's access log records URLs). A refused stream throws ApiError with its status.
    openStream: async (signal: AbortSignal): Promise<ReadableStream<Uint8Array>> => {
        const response = await fetch(`${apiClient.defaults.baseURL}/stream`, {
            headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
            signal,
        });
        if (!response.ok || !response.body)
            throw new ApiError(`Live updates refused (${response.status})`, response.status);
        return response.body;
    },

    // Get request queue
    getQueue: async (limit = 50) => {
        return apiClient.get<QueueItem[], QueueItem[]>('/requests/queue', { params: { limit } });
    },

    // Submit a new request, with the reporter's corrections to the preview if any. The same
    // client_message_id again returns the request it made (200), so a retry never makes two.
    submitRequest: async (
        raw_text: string,
        corrections?: SubmitCorrections,
        client_message_id?: string,
    ) => {
        return apiClient.post<CrisisRequest, CrisisRequest>('/requests/submit', {
            raw_text,
            corrections,
            client_message_id,
        });
    },

    // ----- reference codes -----
    // Public: where a report stands, and nothing else about it
    getStatus: async (code: string) => {
        return apiClient.get<StatusLookup, StatusLookup>(`/status/${encodeURIComponent(code)}`);
    },
    // Dispatchers: the whole request
    findByCode: async (code: string) => {
        return apiClient.get<CrisisRequest, CrisisRequest>(
            `/requests/by-code/${encodeURIComponent(code)}`,
        );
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

    // ----- one request: detail, history, timeline and the dispatcher's actions -----
    getRequest: async (requestId: string) => {
        return apiClient.get<CrisisRequest, CrisisRequest>(`/requests/${requestId}`);
    },
    getDispatches: async (requestId: string) => {
        return apiClient.get<DispatchLogItem[], DispatchLogItem[]>(
            `/requests/${requestId}/dispatches`,
        );
    },
    // Newest first
    getEvents: async (requestId: string) => {
        return apiClient.get<AuditEvent[], AuditEvent[]>(`/requests/${requestId}/events`);
    },

    // The messages sent to a request's reporter on their channel (none for the web)
    getMessages: async (requestId: string) => {
        return apiClient.get<OutboundMessage[], OutboundMessage[]>(
            `/requests/${requestId}/messages`,
        );
    },
    changeStatus: async (requestId: string, change: StatusChange) => {
        return apiClient.post<CrisisRequest, CrisisRequest>(
            `/requests/${requestId}/status`,
            change,
        );
    },
    correctQuantity: async (requestId: string, requested_quantity: number, reason?: string) => {
        return apiClient.post<CrisisRequest, CrisisRequest>(`/requests/${requestId}/quantity`, {
            requested_quantity,
            reason: reason || undefined,
        });
    },

    // ----- admin: providers and resources (admins only; the reads take a dispatcher too) -----
    listProviders: async () => {
        return apiClient.get<Provider[], Provider[]>('/providers', { params: { limit: 500 } });
    },
    createProvider: async (name: string) => {
        return apiClient.post<Provider, Provider>('/providers', { name });
    },
    renameProvider: async (providerId: string, name: string) => {
        return apiClient.patch<Provider, Provider>(`/providers/${providerId}`, { name });
    },
    listResources: async (resourceType?: ResourceType, includeArchived = false) => {
        return apiClient.get<Resource[], Resource[]>('/resources', {
            params: { resource_type: resourceType, include_archived: includeArchived, limit: 500 },
        });
    },
    createResource: async (body: ResourceCreate) => {
        return apiClient.post<Resource, Resource>('/resources', body);
    },
    updateResource: async (resourceId: string, body: ResourceUpdate) => {
        return apiClient.patch<Resource, Resource>(`/resources/${resourceId}`, body);
    },
    // A signed change with a reason: never "set to" (ADR 0026)
    changeStock: async (resourceId: string, change: number, reason: string) => {
        return apiClient.post<Resource, Resource>(`/resources/${resourceId}/stock`, {
            change,
            reason,
        });
    },
    getResource: async (resourceId: string) => {
        return apiClient.get<Resource, Resource>(`/resources/${resourceId}`);
    },
    // Newest first, with the request each went to
    getResourceDispatches: async (resourceId: string) => {
        return apiClient.get<ResourceDispatch[], ResourceDispatch[]>(
            `/resources/${resourceId}/dispatches`,
        );
    },
    // Newest first
    getResourceEvents: async (resourceId: string) => {
        return apiClient.get<AuditEvent[], AuditEvent[]>(`/resources/${resourceId}/events`);
    },
    // Admins only. Newest first; beforeId pages back from the smallest id of the last page.
    listAudit: async (limit: number, entityType?: AuditEntityType, beforeId?: number) => {
        return apiClient.get<AuditLogItem[], AuditLogItem[]>('/audit', {
            params: { limit, entity_type: entityType, before_id: beforeId },
        });
    },
    archiveResource: async (resourceId: string) => {
        return apiClient.post<Resource, Resource>(`/resources/${resourceId}/archive`);
    },
    restoreResource: async (resourceId: string) => {
        return apiClient.post<Resource, Resource>(`/resources/${resourceId}/restore`);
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
