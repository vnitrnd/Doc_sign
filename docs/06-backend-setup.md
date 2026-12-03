# 6. Backend installation and Render deployment

## Role
`server/server.js` implements the document-job REST API and WebSocket relay. WebSocket relays SDP/ICE signaling and control messages. Video media itself travels over WebRTC; TURN may relay media when direct ICE connectivity is unavailable.

## Local setup

```powershell
node --version
npm --version
cd server
npm ci
npm start
```

The package start script runs `node server.js`. Default local port is 3000 unless `PORT` is set.

Test `http://localhost:3000/` and `http://localhost:3000/healthz`.

## Render
1. Create/open a Render Web Service connected to `vnitrnd/Doc_sign`.
2. Select branch `main`.
3. Set Root Directory to `server`.
4. Set Build Command to `npm ci`.
5. Set Start Command to `npm start`.
6. Deploy and inspect logs.
7. Verify `/healthz`.
8. Set host `DOCSIGN_BACKEND_URL` and confirm Android points to the same deployed service.

## Routes
- `GET /`, `GET /healthz`
- `POST /api/documents/upload`
- `GET /api/documents/pending`
- `GET /api/documents/:id/image`
- `POST /api/documents/:id/ack`
- `POST /api/documents/:id/cancel`
- `POST /api/documents/:id/pause`
- `POST /api/documents/:id/resume`
- `GET /api/documents/:id/cancel-status`
- `POST /api/documents/:id/cancelled`

## Prototype storage limitation
Job metadata is held in an in-memory object and images are stored in `server/storage`. There is no database. Process restart clears job metadata; local files may not survive instance replacement/redeploy unless persistent storage is configured.

## Security warning
The Android UI prompts for a pairing code, but the reviewed REST handlers and WebSocket relay do not visibly enforce the derived pairing key. Do not treat the prompt as server-side authentication. Implement and test backend authorization before exposing the service to untrusted users or handling sensitive documents. Never publish TURN secrets, tokens or private document data.
