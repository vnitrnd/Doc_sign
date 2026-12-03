# 10. Step-by-step application walkthrough

Replace suggested image filenames with real screenshots/photos from the current build. Annotate controls with numbered arrows; redact personal content, pairing codes and credentials.

## Phase A — Host preparation

### 1. Prepare hardware
Place paper on the Bachin TA4, mount/align the pen, position USB camera over the page, and connect camera and plotter to host PC.
**Evidence:** `images/01-hardware-setup.jpg`

### 2. Launch host controller
From `host/`, activate the virtual environment and run `python host_app.py`. Select Webcam, camera orientation and Machine port.
**Evidence:** `images/02-host-controller.png`

### 3. Connect host
Click Connect. Wait for Machine ready. Confirm relay connection and machine initialization in the log. Camera-only mode permits live view but cannot plot.
**Evidence:** `images/03-host-connected.png`

## Phase B — Android capture

### 4. Pair phone
Launch DocSign Pro and enter the eight-character code displayed by the host.
**Evidence:** `images/04-pairing-code.png`

### 5. Check live feed
Wait for host camera to appear. Demonstrate zoom/pan and quality selection if required.
**Evidence:** `images/05-live-camera-feed.png`

### 6. Capture document
Tap capture. Android sends a capture message over signaling WebSocket; host returns still image and suggested page corners.
**Evidence:** `images/06-document-capture.png`

### 7. Adjust crop
Inspect all four corners. Drag markers if necessary, confirm crop or retake. App warps the selected page.
**Evidence:** `images/07-crop-adjustment.png`

## Phase C — Signature

### 8. Draw signature
Use finger/stylus in Doodle editor. Show actual thickness, zoom, undo, redo and clear controls present in the build.
**Evidence:** `images/08-signature-editor.png`

### 9. Preview
Inspect signature placement and appearance. Placement is operator-controlled; do not claim automatic signature-field placement.
**Evidence:** `images/09-signature-preview.png`

### 10. Submit
Approve the signature. App checks host machine status, renders doodle PNG, normalizes stroke coordinates and uploads multipart data.
**Evidence:** `images/10-upload-submission.png`

## Phase D — Plot

### 11. Backend and host pickup
Backend validates upload and marks job pending. Host polls pending jobs and receives strokes.
**Evidence:** `images/11-backend-job.png`

### 12. Generate G-code
Host maps page points to millimetres, applies calibration, smooths paths and streams G-code to GRBL.
**Evidence:** `images/12-host-gcode-log.png`

### 13. Physical plotting
Observe pen-up travel, pen-down drawing and return-to-origin. Test pause/resume/stop on scrap paper first.
**Evidence:** `images/13-plotter-in-operation.jpg`

## Phase E — Output

### 14. Inspect final document
Compare physical output with app preview and record scale/position differences.
**Evidence:** `images/14-final-plotted-document.jpg`

### 15. Export PDF
Use cropped scan or signed-page scan export/share. Signed-page scan requests a fresh host camera capture and reuses saved crop corners when available.
**Evidence:** `images/15-pdf-export.png`

## Annotation convention
Numbered circles = action order; arrows = exact control; captions = action, system response and expected result. Keep original unannotated evidence.
