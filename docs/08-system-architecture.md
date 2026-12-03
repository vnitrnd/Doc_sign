# 8. System architecture

## Camera and signaling path

```mermaid
flowchart LR
    CAM[USB Camera] --> HOST[Windows host / OpenCV]
    HOST --> TRACK[aiortc video track]
    TRACK --> RTC[WebRTC media]
    RTC --> PHONE[Android live view]
    PHONE <-->|WebSocket SDP / ICE| RELAY[Node.js WebSocket relay]
    HOST <-->|WebSocket SDP / ICE| RELAY
    RTC -. optional ICE relay .-> TURN[TURN service]
```

The host captures frames using OpenCV and exposes them through an aiortc video track. Android receives video using its WebRTC library. The Node backend relays signaling/control messages. TURN is an ICE media relay option, not the WebSocket signaling service.

## Document job and plotting path

```mermaid
flowchart TD
    APP[Android signature editor] -->|Multipart PNG + stroke JSON| API[Node REST API]
    API --> JOB[In-memory job + local image]
    HOST[Host job poller] -->|GET pending| API
    API -->|Job and stroke points| HOST
    HOST --> GCODE[Stroke-to-G-code conversion]
    GCODE --> SERIAL[GRBL serial streamer]
    SERIAL --> PLOTTER[Bachin TA4]
    APP -->|Pause / resume / cancel| API
    HOST -->|Poll cancel status| API
```

## Component responsibilities
- OpenCV camera loop: opens, rotates and captures camera frames.
- aiortc host peer: WebRTC answer and outgoing video.
- WebSocket relay: forwards SDP, ICE and control JSON.
- Android LiveFeedSession: signaling and WebRTC receive connection.
- Android editor: capture/crop, signature input, preview and upload.
- Express/Multer API: accepts uploads and maintains pending-job state.
- Host job poller: retrieves jobs and checks pause/cancel flags.
- G-code generator and GRBL streamer: convert strokes and send machine commands.
- Plotter: draws physical signature.

## Pairing security note
The app derives a key from the entered code, but reviewed backend routes and relay do not visibly validate it. Treat backend authorization as unverified until server-side checks are implemented and tested.
