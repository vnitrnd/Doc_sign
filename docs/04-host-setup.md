# 4. Host PC installation and operation

## Install Python
Install Python 3.9 or later on Windows. Include Tcl/Tk and add Python to PATH if appropriate.

```powershell
python --version
python -m pip --version
```

## Clone and install

```powershell
git clone https://github.com/vnitrnd/Doc_sign.git
cd Doc_sign\host
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks activation, use the venv Python executable directly or follow your organization's approved execution-policy guidance.

## Configure environment

Copy `.env.example` to `.env` inside `host/`:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set `DOCSIGN_BACKEND_URL`, `TURN_USER` and `TURN_PASS`. Optional `DOCSIGN_WS_URL` overrides the WebSocket URL derived from the backend URL. Use real service credentials privately. Never commit `.env`.

## Connect hardware and launch

1. Connect USB camera and plotter.
2. Open Device Manager → Ports (COM & LPT) and note the plotter COM port.
3. Run `python host_app.py` from `host/`.
4. In DocSign Host Controller, select Webcam, camera orientation and Machine port.
5. Set pen pressure and X/Y alignment only after checking physical setup.
6. Click Connect and wait for Machine ready.
7. Enter the displayed eight-character pairing code in the Android app.

With no machine port selected, host can run camera-only mode; plotting is unavailable.

## Test and shutdown
Use Draw Test Frame on scrap paper only after confirming origin and safe travel area. Measure output and adjust offsets/scales. Click Disconnect before unplugging devices or closing the app.
