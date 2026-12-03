# 9. Working principle and implementation

## Host startup
The CustomTkinter GUI enumerates cameras and serial ports and presents Devices, Pen & alignment, Actions and Log panels. Connect starts camera capture, crop detection and WebSocket signaling. If a machine port is selected, a plotter thread opens serial and initializes GRBL. Without a machine port, host can operate in camera-only mode.

## Camera and crop
OpenCV/DirectShow captures the USB camera, rotates frames according to selected orientation and attempts recovery after read failures. Host runs page-edge/corner detection. On capture request it returns a still image and suggested corners. Android displays the result and allows corner adjustment before warping the page.

## Live video
Host uses aiortc VideoStreamTrack. Android and host exchange SDP offers/answers and ICE candidates through the backend WebSocket relay. Host defines Low (480p), Medium (1080p) and High (Max) quality presets at 5 FPS. The app can request a region of interest for higher detail while zoomed.

## Android workflow
MainActivity screen states are LiveFeed, Crop, Doodle, WatchSigning and PauseConfirm. App prompts for an eight-character pairing code, connects signaling, receives video, requests capture, and displays suggested page corners. User confirms/adjusts crop, then draws in the signature editor. App can also open a PDF URI and render its first page to a bitmap.

## Signature data
Editor collects stroke paths and widths. App scales canvas coordinates to page bitmap coordinates, normalizes strokes to 595 × 842 points, renders a PNG containing the doodle only, and sends multipart form data containing documentId, pairCode, strokes, pageWidthPts, pageHeightPts and doodleImage.

## Backend and plotting
Backend validates document ID and stroke JSON, limits image size to 10 MB, stores image locally and records a pending job in memory. A new upload marks other pending jobs superseded. Host polls pending jobs, converts points to millimetres, applies X/Y calibration and Y inversion, smooths/resamples paths, generates metric absolute G-code and streams it to GRBL.

## PDF and controls
Android includes PDF creation with page image background and vector signature paths. It exposes cropped-scan export and a signed-paper scan/export flow. Pause/resume/abort are sent to backend routes and acted on by host job loop.

## Limitations
Backend job state is in memory, page dimensions are currently assumed to be 595 × 842 points, physical alignment and pen settings require calibration, and client pairing UI must not be represented as verified backend authentication.
