# 12. Troubleshooting and testing

## Troubleshooting

| Symptom | Checks |
|---|---|
| Host GUI will not start | Python 3.9+, Tcl/Tk, activated venv and pip installation |
| Camera missing | USB connection, Device Manager, permissions and Refresh |
| Camera opens but no frames | DirectShow selection, supported resolution, cable and other camera apps |
| Live feed absent | Backend URL, WebSocket, WebRTC negotiation, ICE/TURN and firewall |
| COM port missing | USB cable, controller power, driver and Device Manager |
| COM access denied | Close serial monitor/other host instance; disconnect and reconnect |
| Machine not ready | 115200 baud, GRBL alarm, Z calibration and controller state |
| Pairing does not connect | Current host code, host relay status and network reachability |
| Capture does not return | Host camera readiness and signaling connection |
| Upload fails | Backend health, endpoint, image size and request logs |
| Plotter does not move | Host job poller, serial state, GRBL errors, origin and G-code |
| PDF export fails | Device storage/media behavior, free space and app status |

## Functional test record

Fill with actual results and attach evidence; do not mark tests passed without running them.

| ID | Test | Expected observation | Result |
|---|---|---|---|
| T01 | Host startup | GUI opens | To be tested |
| T02 | Camera detection | Correct camera listed | To be tested |
| T03 | Plotter detection | Correct COM port listed | To be tested |
| T04 | Host connect | Relay and machine status update | To be tested |
| T05 | Android pairing | Phone connects | To be tested |
| T06 | Live view | Video visible | To be tested |
| T07 | Capture/crop | Image returned; corners adjustable | To be tested |
| T08 | Signature editor | Strokes render | To be tested |
| T09 | Upload | Backend accepts valid job | To be tested |
| T10 | Host pickup | Job received and G-code generated | To be tested |
| T11 | Plot | Signature drawn on scrap paper | To be tested |
| T12 | Pause/resume | Pen lifts and resumes | To be tested |
| T13 | Abort | Job stops and return sequence runs | To be tested |
| T14 | PDF export | Selected PDF saved/shared | To be tested |

## Performance record
If measured, record camera latency, upload-to-host pickup time, plotting duration, physical dimensions versus preview, position error, test conditions and trial count. Do not invent results.

## Report and references
Place the final approved report PDF in `docs/report/`. Redact personal documents and credentials.

Official references:
- https://docs.python.org/3/
- https://docs.opencv.org/
- https://aiortc.readthedocs.io/
- https://pyserial.readthedocs.io/
- https://developer.android.com/
- https://kotlinlang.org/docs/
- https://docs.gradle.org/
- https://nodejs.org/docs/
- https://expressjs.com/
- https://render.com/docs
- https://webrtc.org/

Add the actual Bachin TA4 controller/firmware and camera manuals used.
