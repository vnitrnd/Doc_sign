# 1. Project overview

DocSign is an Android-to-host workflow for capturing a physical document, preparing a handwritten signature, and reproducing it on paper with a Bachin TA4 XY pen plotter.

## Main objectives

1. View physical paper through a USB camera attached to the host PC.
2. Capture a page and adjust its detected crop corners.
3. Draw a signature using touch or stylus input.
4. Preview the page with the signature overlay.
5. Upload a signature PNG and stroke coordinates to the backend.
6. Let the host retrieve the job, generate G-code and operate the plotter.
7. Export/share a cropped scan or a scan of the signed physical page as PDF.

## Components

| Component | Source | Responsibility |
|---|---|---|
| Android client | `app/` | Live view, capture/crop, signature editor, preview, upload and controls |
| Host controller | `host/host_app.py` | Camera, WebRTC peer, job polling, G-code generation and serial control |
| Backend | `server/server.js` | Document-job REST API and WebSocket signaling relay |
| Dependencies | `host/requirements.txt`, `server/package.json` | Python and Node packages |

## Important scope notes

- The host supports camera-only mode if no plotter COM port is selected; live view can work but plotting is unavailable.
- Android can open a PDF and render its first page into the editor.
- Signature placement is operator-controlled in the editor; do not claim automatic signature-field placement.
- The backend job map is in memory and uploaded images are stored locally; this is not a persistent database.
- Current Android page coordinates are normalized to 595 × 842 points.
- Machine origin, pen height, scale and offsets require physical calibration.
