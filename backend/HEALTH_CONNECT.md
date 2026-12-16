# Health Connect contract (Android app → backend)

Most wearables (Samsung, Mi/Xiaomi, Noise, boAt, Garmin, Fitbit, phone-only step counting) do not
offer a cloud API we can call, but their apps write to **Health Connect** on the phone. The CogniSync
Android app reads Health Connect and sends each day's **raw** records to the backend. The server
derives the 16 fatigue-model inputs with the same definitions used in training
(`fatigue_model/docs/engineered_feature.md`, implemented in `backend/health_features.py`), so every
device and every app version is processed identically.

## Flow

1. The student logs in (same session cookie as the web app) and taps **Use Health Connect** in
   Settings, or the app calls `POST /api/health/connect` with `{"provider": "health_connect"}`.
2. The app requests these Health Connect read permissions only:
   `READ_SLEEP`, `READ_STEPS`, `READ_HEART_RATE`, `READ_RESTING_HEART_RATE`.
3. Once a day (and after the student edits data), the app sends the last few completed days to
   `POST /api/health/push`. Resending a day replaces it, so retries and re-sends are safe.
4. Disconnect (`POST /api/health/disconnect`) deletes every record received from Health Connect.

## Request

```json
{"days": [{
  "record_date": "2026-12-14",
  "steps": [{"start": "2026-12-14T08:00:00+05:30", "end": "2026-12-14T08:01:00+05:30", "count": 112}],
  "heart_rate": [{"time": "2026-12-14T08:00:20+05:30", "bpm": 96}],
  "resting_heart_rate": 61,
  "sleep_sessions": [{"start": "2026-12-13T23:10:00+05:30", "end": "2026-12-14T06:50:00+05:30",
                      "stages": [{"start": "...", "end": "...", "stage": "deep"}]}]
}]}
```

- `record_date` is the student's local calendar day. Send timestamps in local time with offset;
  minutes are bucketed by the local clock time. Sleep belongs to the day it **ends**.
- `steps`: `StepsRecord` intervals as stored. Per-minute intensity (active, MVPA, sedentary, peak
  30-minute) is computed only if every interval is ≤ 5 minutes; coarser data gives `total_steps` only.
- `heart_rate`: every `HeartRateRecord` sample. HR features need ≥ 60 minutes with samples.
- `resting_heart_rate`: the day's `RestingHeartRateRecord` value, or omit. Never estimate it on the phone.
- `sleep_sessions[].stages[].stage`: one of `awake`, `sleeping`, `out_of_bed`, `light`, `deep`,
  `rem`, `awake_in_bed`, `unknown` (the `SleepSessionRecord.STAGE_TYPE_*` names in lower case).
  Without stages only `sleep_duration_min` is computed.
- At most 31 days per request; days must be within the last 90 days; each date once per request.
- Omit what the device does not record. Missing data is stored as missing, never as zero.

## Response

`200` with `inserted`, `updated`, `features_computed` (which of the 16 inputs each day produced) and
the connection status. `400` for a malformed day (the message names the field), `401` when not logged
in, `409` when Health Connect is not the connected source.

## Known approximations

- `fitbit_wear_fraction`: minutes with any heart-rate or step record ÷ 1440 (Fitbit counted minutes worn).
- `hr_temporal_consistency`: Pearson lag-10-minute autocorrelation; the training column used
  Evidation's unpublished implementation.
- A band that writes only daily totals yields few inputs; the fatigue model then relies on its
  median imputation, and its coverage is shown to the student.

The Android app itself is not built yet; this endpoint and its tests (`backend/tests/test_health_connect.py`)
are ready for it.
