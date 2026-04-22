// Smart Scheduler browser client.
// VAD runs server-side (Silero). Browser streams raw 32ms Int16 PCM chunks
// at 16kHz continuously. Server detects speech boundaries and drives STT.

(() => {
    const sessionId = crypto.randomUUID();
    const wsProto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${wsProto}//${location.host}/ws/${sessionId}`);
    ws.binaryType = "arraybuffer";

    const statusEl = document.getElementById("status");
    const connEl = document.getElementById("connection-state");
    const transcriptEl = document.getElementById("transcript");
    const eventCardEl = document.getElementById("event-card");
    const eventTitleEl = document.getElementById("event-title");
    const eventLinkEl = document.getElementById("event-link");
    const micButton = document.getElementById("mic-button");

    let audioCtx = null;
    let processor = null;
    let micStream = null;
    let playbackCtx = null;
    let playbackTime = 0;
    let activeSources = [];     // currently-queued TTS source nodes, for barge-in flush

    const TTS_SAMPLE_RATE = 44100;  // must match Cartesia pcm_s16le 44100 Hz
    const MIC_SAMPLE_RATE = 16000;
    const CHUNK_SIZE = 512;     // 32ms @ 16kHz — matches Silero VAD chunk size

    // ---------------- WebSocket ----------------

    ws.addEventListener("open", () => {
        connEl.textContent = "connected";
        updateStatus("idle");
    });

    ws.addEventListener("close", () => {
        connEl.textContent = "disconnected";
        updateStatus("idle");
        stopMic();
    });

    ws.addEventListener("error", (e) => {
        console.error("WS error", e);
        connEl.textContent = "error";
    });

    ws.addEventListener("message", (event) => {
        if (event.data instanceof ArrayBuffer) {
            playPCMChunk(event.data);
            return;
        }
        try {
            const frame = JSON.parse(event.data);
            handleFrame(frame);
        } catch (err) {
            console.warn("bad json frame", err, event.data);
        }
    });

    function handleFrame(frame) {
        switch (frame.type) {
            case "transcript":
                updateChat("user", frame.text);
                break;
            case "agent_response":
                updateChat("agent", frame.text);
                break;
            case "status":
                updateStatus(frame.state);
                break;
            case "interrupt":
                // Server detected barge-in. Discard any queued TTS audio so
                // the user's speech isn't stepped on by leftover playback.
                flushPlayback();
                break;
            case "event_created":
                showEventCard(frame.title, frame.link);
                break;
            case "error":
                console.error("server error:", frame.message);
                updateChat("agent", `Error: ${frame.message}`);
                break;
            default:
                console.debug("unknown frame", frame);
        }
    }

    // ---------------- UI helpers ----------------

    const ORB_STATE_MAP = {
        idle: "idle",
        listening: "listen",
        processing: "think",
        speaking: "speak",
    };

    function updateStatus(state) {
        statusEl.className = `status ${state}`;
        statusEl.textContent = state.charAt(0).toUpperCase() + state.slice(1);
        if (window.setOrbState) {
            window.setOrbState(ORB_STATE_MAP[state] || "idle");
        }
    }

    function updateChat(who, text) {
        const bubble = document.createElement("div");
        bubble.className = `bubble ${who}`;
        bubble.textContent = text;
        transcriptEl.appendChild(bubble);
        transcriptEl.scrollIntoView({ behavior: "smooth", block: "end" });
    }

    function showEventCard(title, link) {
        eventTitleEl.textContent = title || "Event created";
        eventLinkEl.href = link || "#";
        eventCardEl.classList.remove("hidden");
    }

    // ---------------- Playback flush (barge-in) ----------------

    function flushPlayback() {
        activeSources.forEach((src) => {
            try { src.stop(); } catch (_) { /* already ended */ }
        });
        activeSources = [];
        if (playbackCtx) playbackTime = playbackCtx.currentTime;
    }

    // ---------------- Audio conversion ----------------

    function float32ToInt16PCM(float32) {
        const buf = new ArrayBuffer(float32.length * 2);
        const out = new Int16Array(buf);
        for (let i = 0; i < float32.length; i++) {
            const s = Math.max(-1, Math.min(1, float32[i]));
            out[i] = s < 0 ? s * 0x8000 : s * 0x7FFF;
        }
        return buf;
    }

    // ---------------- Microphone streaming ----------------

    async function startMic() {
        if (audioCtx) return;

        micStream = await navigator.mediaDevices.getUserMedia({
            audio: {
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true,
                channelCount: 1,
                sampleRate: MIC_SAMPLE_RATE,
            },
        });

        // AudioContext at 16kHz — browser resamples from mic's native rate.
        audioCtx = new AudioContext({ sampleRate: MIC_SAMPLE_RATE });
        const source = audioCtx.createMediaStreamSource(micStream);

        // ScriptProcessorNode with 512-sample buffer = 32ms @ 16kHz.
        // Matches Silero VAD's expected chunk size exactly.
        processor = audioCtx.createScriptProcessor(CHUNK_SIZE, 1, 1);

        processor.onaudioprocess = (e) => {
            if (ws.readyState !== WebSocket.OPEN) return;
            const float32 = e.inputBuffer.getChannelData(0);
            ws.send(float32ToInt16PCM(float32));
        };

        source.connect(processor);
        // Must connect to destination to keep ScriptProcessorNode alive.
        processor.connect(audioCtx.destination);

        micButton.textContent = "Stop Microphone";
        micButton.classList.add("recording");
        updateStatus("listening");
    }

    function stopMic() {
        if (!audioCtx) return;
        if (processor) { processor.disconnect(); processor = null; }
        if (micStream) { micStream.getTracks().forEach(t => t.stop()); micStream = null; }
        audioCtx.close();
        audioCtx = null;
        flushPlayback();
        micButton.textContent = "Start Microphone";
        micButton.classList.remove("recording");
        updateStatus("idle");
    }

    micButton.addEventListener("click", () => {
        if (audioCtx) {
            stopMic();
        } else {
            startMic().catch((err) => {
                console.error("Mic init error", err);
                alert("Microphone permission denied or AudioContext failed.");
            });
        }
    });

    // ---------------- TTS playback ----------------

    function ensurePlaybackCtx() {
        if (playbackCtx) return playbackCtx;
        playbackCtx = new (window.AudioContext || window.webkitAudioContext)({
            sampleRate: TTS_SAMPLE_RATE,
        });
        playbackTime = playbackCtx.currentTime;
        return playbackCtx;
    }

    function playPCMChunk(arrayBuffer) {
        const ctx = ensurePlaybackCtx();
        // Cartesia via Pipecat → pcm_s16le (Int16). Convert to Float32 for WebAudio.
        const int16 = new Int16Array(arrayBuffer);
        if (int16.length === 0) return;
        const float32 = new Float32Array(int16.length);
        for (let i = 0; i < int16.length; i++) {
            float32[i] = int16[i] / 32768.0;
        }

        const buffer = ctx.createBuffer(1, float32.length, TTS_SAMPLE_RATE);
        buffer.copyToChannel(float32, 0);

        const src = ctx.createBufferSource();
        src.buffer = buffer;
        src.connect(ctx.destination);

        const now = ctx.currentTime;
        const startAt = Math.max(now, playbackTime);
        src.start(startAt);
        playbackTime = startAt + buffer.duration;

        // Track the node so barge-in (server "interrupt" frame) can stop it.
        activeSources.push(src);
        src.onended = () => {
            const idx = activeSources.indexOf(src);
            if (idx !== -1) activeSources.splice(idx, 1);
        };
    }
})();
