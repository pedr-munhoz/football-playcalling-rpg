# Example Map — The app reports its version

Story: #1
DoR version: 1

## Rules and examples

### R1 — The page shows the backend's version
- E1.1 The backend's version is 1.0.0 → an otherwise blank page shows "Version 1.0.0"

### R2 — A backend error shows what the backend responded
- E2.1 The backend responds "500: Internal Server Error" → the page shows that response

### R3 — No answer or no version shows "System unavailable"
- E3.1 The backend has not answered after 10 seconds → "System unavailable"
- E3.2 The backend is switched off → "System unavailable" within 1 second
- E3.3 The backend answers normally with an empty version → "System unavailable"

### R4 — A backend error is recorded and can be read in Grafana
- E4.1 Backend version 1.0.0 responds "500: Internal Server Error" → Grafana has the time, frontend version 1.0.0, backend version 1.0.0 and that error

### R5 — A new release shows on reload
- E5.1 Version 1.0.1 is released and the page is reloaded → "Version 1.0.1"
- E5.2 Version 1.0.1 is released and the page stays open for 30 seconds → it still shows "Version 1.0.0"

### R6 — Each "System unavailable" failure is recorded and can be read in Grafana
- E6.1 The page shows "System unavailable" after a timeout → Grafana has the time, frontend version 1.0.0, backend version "unavailable" and the error "timeout"
- E6.2 The page shows "System unavailable" because the backend is switched off → Grafana has the time, frontend version 1.0.0, backend version "unavailable" and the error "unreachable"
- E6.3 The page shows "System unavailable" because the backend answers with an empty version → Grafana has the time, frontend version 1.0.0, backend version "unavailable" and the error "empty version"

## Questions
- Q1 (resolved) How long to wait for the backend? → 10 seconds (R3).
- Q2 (resolved) Should an open page update itself? → No (R5).
- Q3 (resolved) Where are failure records read? → Grafana Cloud, free plan.
- Q4 (resolved) Which version does a failure record carry? → Always the frontend's; the backend's when available, otherwise "unavailable" (R4, R6).

## Mandatory question types
- Empty/zero case: asked (E3.3)
- Boundaries: asked (E3.1)
- Special cases: asked (E3.2, E3.3)
- Interactions: asked (E5.1, E5.2; no other features exist yet)
