# 2. Hardware requirements

## Host PC
The host targets Windows and uses DirectShow camera enumeration and Windows-specific functionality. Record the tested Windows version, CPU, RAM and available USB ports before final publication.

## Android device
The app module currently sets minimum SDK 24, compile SDK 35 and target SDK 35. Record the tested phone model and Android version. Touchscreen or stylus is used for signature input.

## USB camera
The camera connects to the host PC. The host uses OpenCV/DirectShow and requests MJPG at up to 4000 × 3000; the actual negotiated mode depends on the camera. Record make/model, actual resolution, mounting distance, orientation and lighting.

## Plotter
The project uses a Bachin TA4 XY pen plotter over a USB serial/GRBL-compatible connection. Confirm exact machine revision, controller firmware, work area, pen holder and power supply.

## Accessories
- Camera USB cable and plotter USB cable.
- Compatible pen and A4 paper.
- Stable mounting surface.
- Scrap paper for test-frame and pen-pressure calibration.

## Pre-operation checks
1. Secure the camera and keep the complete page in frame.
2. Place paper flat and mount the pen securely.
3. Connect both devices to the host PC.
4. Identify the plotter COM port in Device Manager.
5. Keep cables clear of moving axes.
6. Test pen-up/pen-down and a small frame on scrap paper before a real document.
