# 5. Android Studio setup and installation

1. Install Android Studio and SDK Platform 35/build tools.
2. The checked-in Gradle daemon toolchain requests JVM 25; verify your JDK/build environment supports it.
3. Open the repository root `Doc_sign` in Android Studio (contains `settings.gradle.kts`).
4. Wait for Gradle sync to finish.

Build from Windows:

```powershell
.\gradlew.bat :app:assembleDebug
```

The debug APK is normally under `app/build/outputs/apk/debug/`; confirm the actual output after build.

## Current module settings
- Application ID: `com.docsign.app`
- minSdk 24; compileSdk and targetSdk 35.
- Java source/target 11.
- Jetpack Compose and generated BuildConfig fields.

The Gradle file reads `DOCSIGN_TURN_USERNAME` and `DOCSIGN_TURN_CREDENTIAL` from the build environment. Configure credentials securely if required by the runtime implementation. Do not commit them.

## Run on a device
1. Enable Developer Options and USB debugging if deploying over USB.
2. Connect device and accept debugging authorization.
3. Select the app run configuration and device in Android Studio.
4. Launch DocSign Pro.
5. Enter the eight-character pairing code displayed in the host application.

Verify pairing, live camera, capture/crop, signature input, submission, machine controls and PDF export on the actual device. A successful build does not prove remote services are reachable.
