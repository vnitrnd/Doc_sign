# DocSign – Remote Document Signing Android App

DocSign is an Android-based remote document signing system that allows users to capture a physical document, add a handwritten signature digitally, and reproduce that signature on paper using an automated XY pen plotter.

The system combines an Android application, a host PC, a Node.js backend deployed on Render, WebRTC-based camera streaming, and a Bachin TA4 pen plotter.

---

## 1. Project Walkthrough

### 1.1 Home Screen

The application opens with a live camera feed, allowing the user to position the document for capture.

![DocSign Home Screen](docs/images/home.png)

### 1.2 Document Detection and Corner Selection

The application detects the document boundaries and allows the user to adjust the detected corners before proceeding.

![Document Corner Detection](docs/images/corners.png)

### 1.3 Document Preview

The captured document can be reviewed before adding a signature.

![Document Preview](docs/images/pdf.png)

### 1.4 Adding a Signature

Users can draw their signature directly on the document using their finger or a stylus. Signature editing tools support adjustments before submission.

![Signature Drawing](docs/images/sign.png)

### 1.5 Signed Document

The signed document can be reviewed after completing the signature.

![Signed Document](docs/images/signed.png)

### 1.6 Final Preview

The final document is displayed for confirmation before sending it to the plotter.

![Final Preview](docs/images/preview.png)

### 1.7 Sending the Signature

After confirmation, the signature data is submitted for processing by the host system.

![Sending Signature](docs/images/send.png)

### 1.8 Plotter in Operation

The host PC processes the received signature data and controls the pen plotter.

![Plotter Signing Process](docs/images/plotter_sign.png)

### 1.9 Final Physical Output

The plotter reproduces the signature on the physical document.

![Completed Plotter Output](docs/images/plotter_signed.png)

---

## 2. System Architecture

The DocSign system consists of four major components:

| Component | Responsibility |
|---|---|
| Android Application | Document capture, editing, signature drawing, preview, and submission |
| Host PC | Camera handling, WebRTC streaming, job processing, G-code generation, and plotter control |
| Render Backend | Receives and manages signature jobs and provides communication between the Android application and host |
| Bachin TA4 Plotter | Physically reproduces the signature on paper |

### Communication Flow

1. The camera connected to the host PC captures the document and provides a live video stream.
2. WebRTC is used for camera streaming, with a TURN server assisting connectivity when direct peer-to-peer communication is not possible.
3. The Android application captures and processes the document.
4. The user draws and confirms the signature.
5. The signature job is submitted to the Node.js backend deployed on Render.
6. The host application retrieves the job and processes the signature coordinates.
7. The host application generates the required G-code commands.
8. Commands are transmitted through the USB serial connection to the Bachin TA4 plotter.
9. The plotter reproduces the signature on the physical document.

### Architecture Overview

```text
                 ANDROID APPLICATION
             ┌────────────────────────┐
             │ Live Camera View       │
             │ Document Capture       │
             │ Signature Drawing      │
             │ Preview & Submission   │
             └───────────┬────────────┘
                         │
              WebRTC Camera Streaming
                         │
                  TURN Server
                         │
                         ▼
                    HOST PC
             ┌────────────────────────┐
             │ Camera Processing      │
             │ WebRTC Handling        │
             │ Job Processing         │
             │ G-code Generation      │
             │ Plotter Communication │
             └───────────┬────────────┘
                         │
                  USB Serial / COM
                         │
                         ▼
                  BACHIN TA4 PLOTTER
                         ▲
                         │
                 Signature Job Data
                         │
                         ▼
                 RENDER BACKEND
                  (Node.js Server)
```

The Render backend handles signature job communication, while the host PC is responsible for processing and controlling the physical plotter.

---

## 3. Repository Structure

```text
Doc_sign/
│
├── app/                         # Android application
│   └── src/
│       └── main/
│           ├── java/
│           ├── res/
│           └── AndroidManifest.xml
│
├── host/                        # Host PC application
│   ├── host_app.py
│   └── requirements.txt
│
├── server/                      # Node.js backend
│   ├── server.js
│   ├── package.json
│   └── package-lock.json
│
├── docs/                        # Project documentation
│   ├── images/                  # Project screenshots
│   │   ├── home.png
│   │   ├── corners.png
│   │   ├── pdf.png
│   │   ├── sign.png
│   │   ├── signed.png
│   │   ├── preview.png
│   │   ├── send.png
│   │   ├── plotter_sign.png
│   │   └── plotter_signed.png
│   │
│   ├── 01-project-overview.md
│   ├── 02-hardware-requirements.md
│   ├── 03-software-requirements.md
│   ├── 04-host-setup.md
│   ├── 05-android-setup.md
│   ├── 06-backend-setup.md
│   ├── 07-plotter-setup.md
│   ├── 08-system-architecture.md
│   ├── 09-working-principle.md
│   ├── 10-application-workflow.md
│   ├── 11-api-reference.md
│   ├── 12-troubleshooting-testing.md
│   └── IMAGE-EVIDENCE-GUIDE.md
│
├── gradle/
├── build.gradle.kts
├── settings.gradle.kts
├── gradlew
├── gradlew.bat
└── README.md
```

---

## 4. Hardware Requirements

- Android smartphone
- Host PC or laptop
- Bachin TA4 XY pen plotter
- USB camera connected to the host PC
- USB connection between host PC and plotter
- A4 paper and suitable pen

## 5. Software Requirements

- Android Studio
- Kotlin
- Java Development Kit
- Python 3
- Node.js and npm
- Git
- Render account for backend deployment
- Metered.ca account for TURN connectivity

---

## 6. Getting Started

### 6.1 Clone the Repository

```bash
git clone https://github.com/vnitrnd/Doc_sign.git
cd Doc_sign
```

### 6.2 Host PC Setup

Navigate to the host directory:

```bash
cd host
```

Create a Python virtual environment:

```bash
python -m venv venv
```

Activate it on Windows:

```powershell
.\venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Configure the environment variables in the host `.env` file as described in the TURN Server Configuration section.

Start the host application:

```bash
python host_app.py
```

Keep the host application running during the signing session.

### 6.3 Backend Setup

Navigate to the server directory:

```bash
cd server
```

Install dependencies:

```bash
npm install
```

Start the backend locally:

```bash
npm start
```

The backend runs locally on its configured port, which defaults to `3000`.

---

## 7. Backend Deployment Using Render

The Node.js backend can be deployed using Render so that the Android application and host PC can communicate through a publicly accessible backend.

### Step 1: Open Render

Visit:

https://render.com/

Sign in or create an account.

### Step 2: Create a Web Service

1. Open the Render Dashboard.
2. Select **New**.
3. Select **Web Service**.
4. Connect your GitHub account if required.
5. Select the repository:

   `vnitrnd/Doc_sign`

### Step 3: Configure the Service

Use the following configuration:

| Setting | Value |
|---|---|
| Name | docsign-backend |
| Branch | main |
| Root Directory | server |
| Runtime | Node |
| Build Command | `npm ci` |
| Start Command | `npm start` |

### Step 4: Deploy

1. Click **Create Web Service**.
2. Wait for the deployment to complete.
3. Confirm that the service status is **Live**.
4. Copy the generated Render service URL.

Example:

```text
https://YOUR-SERVICE-NAME.onrender.com
```

### Step 5: Verify the Backend

Open the following URL in a browser:

```text
https://YOUR-SERVICE-NAME.onrender.com/healthz
```

A successful response indicates that the backend health endpoint is accessible.

### Step 6: Configure the Host Application

Set the backend URL in the host `.env` file:

```env
DOCSIGN_BACKEND_URL=https://YOUR-SERVICE-NAME.onrender.com
```

Replace the example URL with your actual Render service URL.

---

## 8. TURN Server Configuration Using Metered.ca

A TURN server assists WebRTC connectivity when a direct connection between the Android device and host PC cannot be established.

DocSign uses Metered.ca for TURN connectivity.

### Step 1: Create a Metered.ca Account

Visit:

https://www.metered.ca/

Create an account and access the dashboard.

### Step 2: Open TURN Credentials

1. Open the Metered dashboard.
2. Navigate to **TURN Server & SFU**.
3. Open **Credentials**.
4. Create a new TURN credential.
5. Add a label if required.
6. Save the generated username and password.

The dashboard may use slightly different menu names depending on the account interface.

### Step 3: Retrieve ICE Server Information

Use the dashboard's **Get Credential** or **Show ICE Servers Array** option to view the available ICE server configuration.

The configured TURN endpoints include:

```text
turn:standard.relay.metered.ca:80

turns:standard.relay.metered.ca:443?transport=tcp

turn:standard.relay.metered.ca:443?transport=tcp

turn:standard.relay.metered.ca:80?transport=tcp
```

### Step 4: Configure Host Environment Variables

Create or update the `.env` file inside the `host` directory:

```env
DOCSIGN_BACKEND_URL=https://YOUR-SERVICE-NAME.onrender.com

TURN_USER=YOUR_METERED_TURN_USERNAME
TURN_PASS=YOUR_METERED_TURN_PASSWORD
```

Replace the placeholder values with the actual credentials from Metered.ca.

Do not upload the `.env` file or actual TURN credentials to GitHub.

### Step 5: Android TURN Configuration

The Android project contains Gradle configuration fields for TURN credentials:

```kotlin
DOCSIGN_TURN_USERNAME
DOCSIGN_TURN_CREDENTIAL
```

**Important:** The current Android WebRTC implementation must be checked to ensure it reads the generated `BuildConfig.TURN_USERNAME` and `BuildConfig.TURN_CREDENTIAL` values rather than placeholder strings. Configure and verify this before relying on TURN connectivity in the Android application.

Official Metered.ca documentation:

- https://www.metered.ca/docs/turn-server-service/quickstart/
- https://www.metered.ca/docs/turn-server-service/creating-turn-credentials/

---

## 9. Android Application Setup

1. Open Android Studio.
2. Select **Open**.
3. Choose the cloned `Doc_sign` repository.
4. Allow Gradle to sync.
5. Configure the required build environment.
6. Connect an Android device with USB debugging enabled, or use an emulator where supported.
7. Build and run the application.

Alternatively, build the APK from the repository root:

```bash
gradlew.bat assembleDebug
```

The generated APK is normally available under:

```text
app/build/outputs/apk/debug/
```

Refer to `docs/05-android-setup.md` for detailed setup instructions.

---

## 10. Application Workflow

The typical signing process follows these steps:

1. Launch the DocSign Android application.
2. View the live camera feed.
3. Position the document in the camera view.
4. Capture the document.
5. Review and adjust the detected document boundaries.
6. Crop and prepare the document.
7. Draw the required signature using a finger or stylus.
8. Adjust the signature using the available editing tools.
9. Preview the final document.
10. Submit the signature job.
11. The host application retrieves and processes the job.
12. The host generates the corresponding plotter commands.
13. The Bachin TA4 plotter reproduces the signature on paper.
14. The user can monitor the plotting process and use the available pause, resume, or cancel controls.

---

## 11. Plotter Communication

The host application communicates with the Bachin TA4 plotter through a USB serial connection.

The host application processes the signature coordinates and converts the drawing into suitable G-code commands.

Pen movement is controlled using commands that raise and lower the pen. The implementation maps the relevant pen-control operations to the plotter's supported movement commands.

The plotter uses its configured motion and feed settings to reproduce the signature.

**Note:** Physical output accuracy depends on plotter calibration, paper positioning, pen alignment, and coordinate scaling.

---

## 12. Detailed Project Documentation

For detailed technical information, refer to the documentation files in the `docs/` directory.

| Document | Description |
|---|---|
| [Project Overview](docs/01-project-overview.md) | Introduction and objectives |
| [Hardware Requirements](docs/02-hardware-requirements.md) | Hardware components |
| [Software Requirements](docs/03-software-requirements.md) | Software and dependencies |
| [Host Setup](docs/04-host-setup.md) | Host PC configuration |
| [Android Setup](docs/05-android-setup.md) | Android application setup |
| [Backend Setup](docs/06-backend-setup.md) | Backend installation and deployment |
| [Plotter Setup](docs/07-plotter-setup.md) | Plotter configuration |
| [System Architecture](docs/08-system-architecture.md) | System architecture and communication |
| [Working Principle](docs/09-working-principle.md) | Technical working principle |
| [Application Workflow](docs/10-application-workflow.md) | Application operation |
| [API Reference](docs/11-api-reference.md) | Backend API details |
| [Troubleshooting and Testing](docs/12-troubleshooting-testing.md) | Testing and troubleshooting |

---

## 13. Implementation Notes

- The Android application handles document capture, signature creation, editing, and submission.
- WebRTC is used for live camera streaming.
- TURN connectivity is provided through Metered.ca.
- The Node.js backend is deployed using Render.
- The host PC handles job processing and G-code generation.
- The Bachin TA4 plotter receives commands through USB serial communication.
- Physical signature placement and alignment depend on document positioning and plotter calibration.

### Security and Deployment Considerations

- Keep API credentials and environment variables private.
- Do not commit `.env` files or TURN credentials.
- Configure the backend URL according to the deployed Render service.
- The backend's current in-memory job management should not be treated as persistent storage.
- Review backend access controls before deploying the system for public or multi-user use.

---

## 14. References

- [GitHub Repository](https://github.com/vnitrnd/Doc_sign)
- [Render Documentation](https://render.com/docs/deploy-node-express-app)
- [Metered.ca TURN Documentation](https://www.metered.ca/docs/turn-server-service/quickstart/)
- [Android Developers](https://developer.android.com/)
- [WebRTC Documentation](https://webrtc.org/)
- [Node.js Documentation](https://nodejs.org/docs/)
- [Python Documentation](https://docs.python.org/3/)

---

## 15. License

Add the appropriate license information here if the project is distributed under an open-source license.
