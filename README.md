# Remote Document Signing App (DocSign)

An Android-to-host workflow for capturing a physical document, preparing a handwritten signature, and reproducing it on paper with a Bachin TA4 XY pen plotter.

## Repository structure

| Path | Purpose |
|---|---|
| `app/` | Android application (Kotlin / Jetpack Compose) |
| `host/` | Windows host controller, camera streaming and GRBL plotter control |
| `server/` | Node.js backend, document-job API and WebSocket signaling relay |
| `gradle/` | Gradle wrapper and dependency version catalog |
| `docs/` | Technical installation, architecture and operating manual |

## Documentation chapters

1. [Project overview](docs/01-project-overview.md)
2. [Hardware requirements](docs/02-hardware-requirements.md)
3. [Software requirements](docs/03-software-requirements.md)
4. [Host PC installation and operation](docs/04-host-setup.md)
5. [Android Studio setup](docs/05-android-setup.md)
6. [Backend installation and Render deployment](docs/06-backend-setup.md)
7. [Bachin TA4 setup and calibration](docs/07-plotter-setup.md)
8. [System architecture](docs/08-system-architecture.md)
9. [Working principle](docs/09-working-principle.md)
10. [Step-by-step application workflow](docs/10-application-workflow.md)
11. [Backend API and signaling reference](docs/11-api-reference.md)
12. [Troubleshooting and testing](docs/12-troubleshooting-testing.md)
13. [Screenshot/evidence guide](docs/IMAGE-EVIDENCE-GUIDE.md)

## Quick setup

### Windows host

```powershell
git clone https://github.com/vnitrnd/Doc_sign.git
cd Doc_sign\host
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
python host_app.py
```

Configure `DOCSIGN_BACKEND_URL`, `TURN_USER` and `TURN_PASS` privately in `host/.env`. Optional `DOCSIGN_WS_URL` can override the derived WebSocket URL. Never commit `.env`.

### Backend

```powershell
cd ..\server
npm ci
npm start
```

For Render, use `server` as the service root, `npm ci` as the build command and `npm start` as the start command.

### Android

Open the repository root in Android Studio and allow Gradle sync to complete. Build with:

```powershell
.\gradlew.bat :app:assembleDebug
```

Current app configuration: application ID `com.docsign.app`, min SDK 24, compile/target SDK 35 and Java source/target compatibility 11.

## Architecture notes

- Camera video is transported using WebRTC. WebSocket is used for signaling and control messages, not as the video transport.
- The Node backend provides REST endpoints for document jobs and a WebSocket signaling relay.
- The host polls for pending jobs, converts stroke coordinates to G-code and controls the plotter over USB serial.
- The current backend keeps job metadata in memory and uploaded images in local storage; it is not a persistent database.
- The Android source currently normalizes page coordinates to 595 × 842 points. Physical scale and alignment must be calibrated on the actual plotter.
- Pairing UI exists, but the reviewed backend routes/relay do not visibly enforce the derived pairing key. Do not treat it as verified server-side authentication without further implementation and testing.

Add genuine, redacted screenshots under `docs/images/`, architecture exports under `docs/diagrams/`, and the approved final report under `docs/report/`.
