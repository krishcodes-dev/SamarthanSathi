# SamarthanSathi frontend UX audit
Audited from GitHub `krishcodes-dev/SamarthanSathi`, `main` tree `7eb0efa81ef03e9ef8a9c61c237a9a614ff76b30`, 2026-12-12. Static source review only; no browser runtime, compiled bundle or accessibility automation has been executed.

| Priority | Finding | Evidence | Recommendation |
|---|---|---|---|
| P0 | Core reporter first action mislabelled | `src/components/CreateRequestForm.tsx` calls `api.previewRequest()` but button says `Submit Report` | Rename to `Review report`; distinguish review and final send; add tests. |
| P0 | Modal accessibility needs verification/remediation | `src/components/Modal.tsx`, `ConfirmationDialog.tsx`, `pages/Dashboard.tsx` custom `role=dialog`, no explicit focus trap and restore | Share accessible dialog primitive, focus trap, Escape/return focus tests, mobile full screen alternative. |
| P0 | Active feedback can disappear if naive queue redesign | `RequestCard.tsx` held feedback state and `useStore.hold(id)` | Keep held state and mounted feedback across SSE/refetch, including request fulfillment. |
| P0 | NLP confidence should not become certainty | `ResourceMatchCard.tsx` shows % match; urgency rules in `CLAUDE.md` | Clearly label ranking score, show reasoning and original message; avoid guaranteed aid/arrival. |
| P1 | Dashboard relies on long card stack | `Dashboard.tsx` maps `RequestCard` into a `max-w-5xl` vertical list | Split summary/detail at >=1280; mobile queue-first; keep existing `/requests/:id`. |
| P1 | Multiple nested expanders increase scanning friction | `RequestCard.tsx` has reasoning, matches and details toggles | Move core details into persistent pane; make advanced reasoning secondary. |
| P1 | Marketing lacks premium storytelling but already has useful content | `LandingPage.tsx`, `PipelineVisualizer.tsx` | Reuse real pipeline explanation in scroll narrative; reduce generic cards and avoid auto-loop on reduced motion. |
| P1 | Connected vs live are distinct states | `Dashboard.tsx` backendStatus and `LiveStatus.tsx` SSE grace | Clearly display both without making offline data seem fresh. |
| P1 | Existing theme has no semantic tokens | `index.css` and empty `tailwind.config.js` extension | Introduce CSS variables, accessible light/dark, reuse global primitives. |
| P1 | Mobile admin is workflow-heavy | `Resources.tsx`, `ResourceControls.tsx`, `AdminProviders.tsx` | Responsive labelled cards/forms, sticky safe-area actions, keyboard-safe editing. |
| P2 | Public status lookup valuable but underplayed | `StatusPage.tsx`, `LandingPage.tsx` | Put `Check a report` in hero/nav/footer, link receipt, avoid inventing live tracking. |
| P2 | Demo material already carefully disclosed | `DemoBanner.tsx`, `DemoAccounts.tsx`, `ReportPage.tsx` | Preserve and prominently display truthful demo/limitations; do not hide disclosures for aesthetics. |

## Files and page inventory
- Routing: `src/App.tsx`, signed-in guard `src/components/RequireAuth.tsx`.
- Public: `src/pages/LandingPage.tsx`, `ReportPage.tsx`, `StatusPage.tsx`, `LoginPage.tsx`.
- Dispatcher: `src/pages/Dashboard.tsx`, `RequestDetail.tsx`, `Resources.tsx`, `ResourceDetail.tsx`.
- Admin: `src/pages/admin/AdminProviders.tsx`, `AdminAudit.tsx`.
- Shared visuals: `src/index.css`, `tailwind.config.js`, `ScreenLayout.tsx`, `ScreenNav.tsx`, `RequestCard.tsx`, `ResourceMatchCard.tsx`, `PipelineVisualizer.tsx`, `UrgencyBadge.tsx`, `ConfidenceBadge.tsx`, `ChannelBadge.tsx`, `ReasoningPanel.tsx`, `Timeline.tsx`.
- Critical interactions: `CreateRequestForm.tsx`, `ConfirmationDialog.tsx`, `DispatchButton.tsx`, `DispatchFeedback.tsx`, `RequestActions.tsx`, `ResourceControls.tsx`, `Modal.tsx`.
- Live/data: `src/store/useStore.ts`, `useSession.ts`, `src/utils/useLiveEvents.ts`, `src/components/LiveStatus.tsx`, `src/api/client.ts`, generated `schema.ts`.

## Nonnegotiable redesign invariants
Preserve route protections, role-aware nav, reference code and public status, review/correction gating, idempotent message ID, exact U1–U5 labels, on-screen backend wake/offline states, SSE reconnect grace, held post-dispatch feedback, server-validated allocations, audit trail, admin-specific provider/inventory controls. Avoid backend changes and do not hand-edit generated API types. Test with existing suites first.
