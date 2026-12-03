# 3. Software requirements

## Host PC

The checked-in `host/requirements.txt` lists:

| Package | Purpose |
|---|---|
| customtkinter | Host controller GUI |
| opencv-python | Camera capture and image processing |
| numpy | Image and coordinate calculations |
| aiortc, av | WebRTC peer/video frame handling |
| websockets | WebSocket signaling |
| pyserial | GRBL serial communication |
| requests | Backend REST calls |
| pygrabber, comtypes, cv2-enumerate-cameras | Windows camera enumeration |
| python-dotenv | Load local environment variables |

The requirements file recommends Python 3.9+. Include Tcl/Tk when installing Python because the GUI uses Tkinter through CustomTkinter.

## Android toolchain

Current checked-in configuration:
- Application ID/namespace: `com.docsign.app`
- compileSdk 35, minSdk 24, targetSdk 35
- Java source/target compatibility 11
- Android Gradle Plugin version catalog: 9.4.1
- Kotlin version catalog: 2.0.21
- Gradle wrapper: 9.7.1
- Gradle daemon JVM toolchain: 25

The app uses Jetpack Compose, ML Kit Document Scanner dependency, OkHttp 4.12.0, Stream WebRTC Android 1.3.9 and Kotlin coroutines Android 1.8.1. See `app/build.gradle.kts` and `gradle/libs.versions.toml`.

The manifest declares INTERNET and ACCESS_NETWORK_STATE. The camera is attached to the host PC, not the Android device.

## Backend
`server/package.json` defines a CommonJS Node application with Express, Multer and ws. Its start script runs `node server.js`.

Record actual versions used in testing:

```powershell
python --version
node --version
npm --version
```

Also record Android Studio, SDK/build tools and the JDK actually used.
