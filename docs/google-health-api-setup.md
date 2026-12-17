# Google Health API setup for CogniSync

This is the Phase 0 setup checklist from the CogniSync PRD. It is for the direct Google Health API (`health.googleapis.com`), not Health Connect or the Google Cloud Healthcare API.

## Current state

The Google Cloud project `cognisync-health-dev` exists, Google Health API is enabled, and the OAuth branding is configured for `CogniSync` with an External audience in Testing. The support and developer contact email are configured in Cloud Console. The Google API Services User Data Policy was accepted for this project.

The repository still has no backend, account system, database, or deployment URL. The OAuth client, exact app redirect URI, test-user list, data-access scopes, and health-data proof of concept remain to be completed. Do not put downloaded credentials or user tokens in this repository.

## 1. Create a development Cloud project

1. Sign in to [Google Cloud Console](https://console.cloud.google.com/) and select `cognisync-health-dev`.
2. Confirm **APIs & Services → Enabled APIs & services** lists Google Health API.
3. Confirm **Google Auth Platform** has an External audience and keep publishing status in Testing during the proof of concept.
4. Add each Google account used for testing under **Audience → Test users**.
5. Under **Data Access**, add only the scopes needed for the current prototype:
   - `https://www.googleapis.com/auth/googlehealth.sleep.readonly`
   - `https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly`
6. Create a **Web application** OAuth client. Google’s setup guide currently instructs developers to register `https://www.google.com` as the authorized redirect URI for initial setup/codelab. Confirm the redirect URI supported for the actual deployed server callback before building production OAuth; the repository has no callback URL yet.
7. Download the OAuth client JSON and keep it outside the repository in a secrets manager or a local ignored file.

Use separate Cloud projects and OAuth clients for development, staging, and production. Google currently documents a 100-user cap for an unverified app and a third-party security review to support more than 100 users. The Google Health API documentation says all its scopes are Restricted and require a privacy and security review for access. Check the current policy and eligibility before planning a public launch.

## 2. Check account and source eligibility

The person authorizing must use a Google account linked to Google Health and have supported data synced there. A successful OAuth grant alone does not prove the account is linked or that records exist. Immediately after exchanging the authorization code, call:

```http
GET https://health.googleapis.com/v4/users/me/identity
Authorization: Bearer <access-token>
Accept: application/json
```

Handle `ACCOUNT_NOT_LINKED` as a recoverable connection state and guide the user to link Google Health. Do not treat an empty data response as zero sleep or activity. Validate actual source-device coverage during the proof of concept; supported data types vary by source.

## 3. OAuth and token handling requirements

- Use the OAuth 2.0 authorization-code flow on the server. Request `access_type=offline` for refresh capability and use a per-request cryptographically random `state` value to prevent CSRF.
- Exchange codes at `https://oauth2.googleapis.com/token`; call the API with `Authorization: Bearer …`.
- Keep client secrets and access/refresh tokens on the server. Never expose them in browser code, URLs, logs, or source control.
- Store refresh tokens encrypted at rest, keyed to CogniSync’s authenticated internal student ID. The application does not yet have an identity system or encrypted token store, so do not persist tokens until those exist.
- Access tokens are short-lived. Refresh tokens may be absent on repeat authorization, expire, or be revoked. Handle re-consent and disconnect/revocation cleanly.
- Request the two read-only scopes above only when the user opts in. Do not request heart-rate, health-measurement, or write scopes for the PRD’s initial sleep/activity feature.
- Call `getIdentity` after token exchange and record sync provenance, source timestamps, sync timestamps, and data quality.

## 4. Initial read-only proof of concept

After OAuth succeeds, verify data-type access using the stable v4 API. Use a small date range and follow pagination (`nextPageToken`) where present:

```http
GET https://health.googleapis.com/v4/users/me/dataTypes/sleep-session/dataPoints
GET https://health.googleapis.com/v4/users/me/dataTypes/steps/dataPoints
GET https://health.googleapis.com/v4/users/me/dataTypes/active-minutes/dataPoints
Authorization: Bearer <access-token>
Accept: application/json
```

Confirm exact identifiers and supported operations against the current [data types reference](https://developers.google.com/health/data-types). Capture which data types return records for each test source, their units and time-zone fields, freshness, overlap/duplication behaviour, and missing-data cases. The API supports a reconciled stream for deduplicated interval data; assess it for interval-based types before building incremental sync.

## 5. What remains before an in-app connection can be implemented

The next implementation step depends on choosing the backend and adding the app foundation. At minimum CogniSync needs:

- A backend framework and public HTTPS callback URL.
- Student authentication and a stable internal student ID.
- Encrypted token storage and key management.
- A consent/disconnect UI and health connection state.
- A sync worker with idempotency, pagination, expiry/retry, and source provenance.
- A data model for imported observations that preserves missingness and timestamps.

The PRD proposes Flask or FastAPI but does not select one. This checklist deliberately does not create an isolated OAuth server or token database before that architecture exists.

## References

- [Google Health API setup](https://developers.google.com/health/setup)
- [Google Health API overview and stability channels](https://developers.google.com/health/about)
- [Google Health API data types and scopes](https://developers.google.com/health/data-types)
- [Make your first Google Health API call](https://developers.google.com/health/codelabs/make-your-first-api-call)
- [Google Health API endpoints](https://developers.google.com/health/endpoints)
