// Minimal backend: receives the signed doodle from the phone app,
// serves it to the computer-side listener, and acts as a WebRTC signaling relay.
//
// Run: npm install express multer ws && node server.js

const express = require("express");
const multer = require("multer");
const fs = require("fs");
const path = require("path");
const http = require("http");
const WebSocket = require("ws");

// Never let one bad socket / request take the whole relay down.
process.on("uncaughtException", (e) => console.error("uncaughtException:", e?.message || e));
process.on("unhandledRejection", (e) => console.error("unhandledRejection:", e?.message || e));

const app = express();
const server = http.createServer(app);
const wss = new WebSocket.Server({ server });

app.get("/healthz", (_req, res) => res.json({ ok: true, peers: peers.size }));

app.get("/", (req, res) => {
  res.json({
    ok: true,
    service: "docsign-backend",
    routes: [
      "POST /api/documents/upload",
      "GET /api/documents/pending",
      "GET /api/documents/:id/image",
      "POST /api/documents/:id/ack",
      "POST /api/documents/:id/cancel",
      "POST /api/documents/:id/pause",
      "POST /api/documents/:id/resume",
      "GET /api/documents/:id/cancel-status",
      "POST /api/documents/:id/cancelled",
    ],
  });
});
const PORT = process.env.PORT || 3000;

const STORAGE_DIR = path.join(__dirname, "storage");
fs.mkdirSync(STORAGE_DIR, { recursive: true });

const upload = multer({
  dest: STORAGE_DIR,
  limits: { fileSize: 10 * 1024 * 1024 },
});
const jobs = Object.create(null);

function validStrokes(strokes) {
  if (!Array.isArray(strokes) || strokes.length > 500) return false;
  let pointCount = 0;
  return strokes.every((stroke) => {
    if (!Array.isArray(stroke)) return false;
    pointCount += stroke.length;
    if (pointCount > 100000) return false;
    return stroke.every((point) =>
      point &&
      Number.isFinite(Number(point.x)) &&
      Number.isFinite(Number(point.y))
    );
  });
}

app.post("/api/documents/upload", upload.single("doodleImage"), (req, res) => {
  const { documentId, strokes, pageWidthPts, pageHeightPts } = req.body;
  if (!documentId || !req.file) {
    return res.status(400).json({ error: "documentId and doodleImage are required" });
  }

  if (!/^[A-Za-z0-9_-]{1,100}$/.test(documentId)) {
    fs.unlink(req.file.path, () => {});
    return res.status(400).json({ error: "documentId contains unsupported characters" });
  }

  let parsedStrokes = [];
  try {
    parsedStrokes = strokes ? JSON.parse(strokes) : [];
  } catch (_error) {
    fs.unlink(req.file.path, () => {});
    return res.status(400).json({ error: "strokes must be valid JSON" });
  }
  if (!validStrokes(parsedStrokes)) {
    fs.unlink(req.file.path, () => {});
    return res.status(400).json({ error: "strokes must contain finite x/y points" });
  }

  // SAFETY: there is exactly one physical plotter, so only the document the
  // phone just uploaded should ever be eligible to be drawn. Previously an
  // older document that was never claimed by the host (uploaded while it was
  // offline, or abandoned mid-signature by pressing "Sign Again"/"New
  // Document") stayed "pending_machine" in memory indefinitely — the very
  // next time ANY host connected, it would silently resurface and get drawn
  // on whatever paper was currently on the bed. Every new upload now retires
  // any other still-queued job first, so a stale job can never come back.
  for (const [otherId, otherJob] of Object.entries(jobs)) {
    if (otherId !== documentId && otherJob.status === "pending_machine") {
      otherJob.status = "superseded";
      console.log(`Document ${otherId} superseded by new upload ${documentId}; it will not be drawn.`);
    }
  }

  jobs[documentId] = {
    status: "pending_machine",
    imagePath: req.file.path,
    strokes: parsedStrokes,
    pageWidthPts: Number(pageWidthPts) || 0,
    pageHeightPts: Number(pageHeightPts) || 0,
    cancelRequested: false,   
    pauseRequested: false,    
    createdAt: new Date().toISOString(),
  };

  console.log(`Received signed document: ${documentId}`);
  res.json({ ok: true, documentId });
});

app.use((error, _req, res, _next) => {
  if (error && error.code === "LIMIT_FILE_SIZE") {
    return res.status(413).json({ error: "Image exceeds the 10 MB upload limit" });
  }
  console.error("Request failed:", error?.message || "unknown error");
  return res.status(400).json({ error: "Invalid request" });
});

app.get("/api/documents/pending", (req, res) => {
  const pending = Object.entries(jobs)
    .filter(([, job]) => job.status === "pending_machine")
    .map(([documentId, job]) => ({
      documentId,
      imageUrl: `/api/documents/${documentId}/image`,
      strokes: job.strokes,
      pageWidthPts: job.pageWidthPts,
      pageHeightPts: job.pageHeightPts,
      createdAt: job.createdAt,
    }));
  res.json(pending);
});

app.get("/api/documents/:id/image", (req, res) => {
  const job = jobs[req.params.id];
  if (!job) return res.status(404).end();
  res.sendFile(path.resolve(job.imagePath));
});

app.post("/api/documents/:id/ack", (req, res) => {
  const job = jobs[req.params.id];
  if (!job) return res.status(404).json({ error: "not found" });
  job.status = "sent_to_machine";
  console.log(`Document ${req.params.id} handed off to Bachin Draw`);
  res.json({ ok: true });
});

app.post("/api/documents/:id/cancel", (req, res) => {
  const job = jobs[req.params.id];
  if (!job) return res.status(404).json({ error: "not found" });
  job.cancelRequested = true;
  // If the host hasn't claimed this job yet (still sitting in the pending
  // queue — e.g. it was offline when this was uploaded), drop it out of
  // /pending immediately instead of leaving the flag to be noticed "whenever
  // a host eventually connects". A host that connects later must never pick
  // this one up and start drawing it.
  if (job.status === "pending_machine") {
    job.status = "cancelled";
  }
  console.log(`Abort requested for document ${req.params.id}`);
  res.json({ ok: true });
});

app.post("/api/documents/:id/pause", (req, res) => {
  const job = jobs[req.params.id];
  if (!job) return res.status(404).json({ error: "not found" });
  job.pauseRequested = true;
  console.log(`Pause requested for document ${req.params.id}`);
  res.json({ ok: true });
});

app.post("/api/documents/:id/resume", (req, res) => {
  const job = jobs[req.params.id];
  if (!job) return res.status(404).json({ error: "not found" });
  job.pauseRequested = false;
  console.log(`Resume requested for document ${req.params.id}`);
  res.json({ ok: true });
});

app.get("/api/documents/:id/cancel-status", (req, res) => {
  const job = jobs[req.params.id];
  if (!job) return res.status(404).json({ error: "not found" });
  res.json({ cancelRequested: job.cancelRequested, pauseRequested: job.pauseRequested });
});

app.post("/api/documents/:id/cancelled", (req, res) => {
  const job = jobs[req.params.id];
  if (!job) return res.status(404).json({ error: "not found" });
  job.status = "cancelled";
  console.log(`Document ${req.params.id} was cancelled mid-signing`);
  res.json({ ok: true });
});

// WebRTC Signaling Relay & Command Bus
const peers = new Set();
wss.on("error", (e) => console.error("wss error:", e?.message || e));
wss.on("connection", (ws) => {
  ws.isAlive = true;
  peers.add(ws);
  ws.on("pong", () => { ws.isAlive = true; });
  ws.on("error", (e) => console.error("ws error:", e?.message || e));
  ws.on("message", (message) => {
    ws.isAlive = true;
    // Relay SDP offers/answers and custom JSON commands like "capture"
    const text = message.toString();
    for (const peer of peers) {
      if (peer !== ws && peer.readyState === WebSocket.OPEN) {
        try { peer.send(text); } catch (_e) {}
      }
    }
  });
  ws.on("close", () => peers.delete(ws));
});

// Heartbeat: drop dead sockets (phone lost signal, PC slept) so they never pile up,
// and keep idle proxies from closing healthy connections.
setInterval(() => {
  for (const ws of peers) {
    if (!ws.isAlive) { peers.delete(ws); try { ws.terminate(); } catch (_e) {} continue; }
    ws.isAlive = false;
    try { ws.ping(); } catch (_e) {}
  }
}, 25000);

// Housekeeping so a server running for months never fills its disk / memory:
// finished or abandoned jobs (and their image files) are removed after 1 hour.
setInterval(() => {
  const cutoff = Date.now() - 60 * 60 * 1000;
  for (const [id, job] of Object.entries(jobs)) {
    if (new Date(job.createdAt).getTime() < cutoff) {
      fs.unlink(job.imagePath, () => {});
      delete jobs[id];
    }
  }
}, 10 * 60 * 1000);

server.listen(PORT, () => {
  console.log(`Backend and Signaling listening on port ${PORT}`);
});