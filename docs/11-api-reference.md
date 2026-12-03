# 11. API and signaling reference

Derived from current `server/server.js`, `MainActivity.kt` and `host_app.py`. Confirm deployed service matches this source.

## REST API

| Method | Route | Purpose |
|---|---|---|
| GET | `/`, `/healthz` | Service metadata and health |
| POST | `/api/documents/upload` | Android multipart upload |
| GET | `/api/documents/pending` | Host retrieves pending jobs |
| GET | `/api/documents/:id/image` | Retrieve uploaded image |
| POST | `/api/documents/:id/ack` | Acknowledge job |
| POST | `/api/documents/:id/cancel` | Request cancellation |
| POST | `/api/documents/:id/pause` | Request pause |
| POST | `/api/documents/:id/resume` | Clear pause request |
| GET | `/api/documents/:id/cancel-status` | Read pause/cancel flags |
| POST | `/api/documents/:id/cancelled` | Mark cancelled |

## Upload fields
Android sends multipart fields:
- `documentId`: job identifier.
- `pairCode`: client-supplied pairing-derived value.
- `strokes`: JSON array of stroke arrays; each point has numeric x/y.
- `pageWidthPts`, `pageHeightPts`: current page dimensions 595 × 842.
- `doodleImage`: PNG image of signature strokes.

Backend validates document ID characters, parses stroke JSON, limits strokes to 500, points to 100,000 and image size to 10 MB.

## Pending job
Host expects jobs containing documentId, imageUrl, strokes, pageWidthPts, pageHeightPts and createdAt. Host discards jobs older than 60 seconds.

## WebSocket messages
Messages include offer, answer, candidate, host_ready, host_status, stream_control, quality, roi, roi_applied, capture and capture_result. These carry signaling/control data; video is WebRTC media.

## Security warning
Current reviewed backend handlers do not visibly validate pairCode or authenticate WebSocket peers. Client pairing UI is not proof of server-side authorization. Add and test server-side access control before public use.
