"use strict";

// Virtual presenter for the voice chatbot: an SVG character whose mouth follows the voice,
// with subtitles under it. With the OpenAI voice the mouth follows the real audio loudness
// (Web Audio analyser); with the browser's built-in voice the mouth movement is simulated.
const avatar = (() => {
  const stage = document.getElementById("avatar-stage");
  const figure = document.getElementById("avatar-figure");
  const mouthOpen = document.getElementById("mouth-open");
  const tongue = document.getElementById("mouth-tongue");
  const mouthClosed = document.getElementById("mouth-closed");
  const subtitle = document.getElementById("avatar-subtitle");
  const speakerLabel = document.getElementById("avatar-speaker");
  const subtitleText = document.getElementById("avatar-subtitle-text");

  let audioCtx = null;
  let analyser = null;
  let samples = null;
  let mode = "none";      // none | audio | browser
  let audioEl = null;
  let sentences = [];     // [{text, end}] end = cumulative character count
  let total = 0;
  let browserChar = 0;    // character index reported by the browser voice
  let browserPulse = 0;   // time of the last word boundary (browser voice)
  let openness = 0;
  let frame = 0;

  // The AudioContext has to be created during a click, or the browser keeps it muted.
  function unlock() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    if (!audioCtx) {
      audioCtx = new Ctx();
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 1024;
      analyser.smoothingTimeConstant = 0.3;
      analyser.connect(audioCtx.destination);
      samples = new Uint8Array(analyser.fftSize);
    }
    if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
  }

  // ---------- microphone waveform ----------
  const wave = document.getElementById("voice-wave");
  const waveCtx = wave.getContext("2d");
  let micStream = null;
  let micSource = null;
  let micAnalyser = null;
  let micData = null;
  let level = 0;

  async function startMic() {
    if (!audioCtx || !navigator.mediaDevices?.getUserMedia) return;
    try {
      micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      return; // no waveform without permission; speech recognition reports its own error
    }
    if (stage.hidden) return stopMic();
    micSource = audioCtx.createMediaStreamSource(micStream);
    micAnalyser = audioCtx.createAnalyser();
    micAnalyser.fftSize = 256;
    micAnalyser.smoothingTimeConstant = 0.7;
    micSource.connect(micAnalyser); // analysed only, never played back
    micData = new Uint8Array(micAnalyser.frequencyBinCount);
  }

  function stopMic() {
    if (micSource) micSource.disconnect();
    if (micStream) micStream.getTracks().forEach((t) => t.stop());
    micStream = micSource = micAnalyser = micData = null;
  }

  // Bars that bounce with the user's voice while listening; flat and faded otherwise.
  function drawWave(now) {
    const w = wave.width, h = wave.height;
    waveCtx.clearRect(0, 0, w, h);
    const listening = figure.dataset.phase === "listening";
    const bars = 40;
    const gap = 4;
    const barW = (w - gap * (bars - 1)) / bars;
    let sum = 0;
    if (micAnalyser && listening) {
      micAnalyser.getByteFrequencyData(micData);
      for (const v of micData) sum += v;
    }
    const target = micData && listening ? Math.min(1, (sum / micData.length) / 70) : 0;
    level += (target - level) * 0.3;
    waveCtx.fillStyle = listening ? "rgba(255,255,255,0.9)" : "rgba(255,255,255,0.35)";
    for (let i = 0; i < bars; i++) {
      const center = 1 - Math.abs(i - (bars - 1) / 2) / (bars / 2); // taller in the middle
      let v = 0.06;
      if (micData && listening) {
        const bin = micData[Math.min(micData.length - 1, 2 + Math.floor((Math.abs(i - bars / 2) / (bars / 2)) * 40))] / 255;
        v = Math.max(0.06, bin * (0.4 + center * 0.8) * Math.min(1, level * 2.5));
      } else if (listening) {
        v = 0.06 + 0.04 * Math.sin(now / 300 + i / 3); // idle breathing while waiting for speech
      }
      const bh = Math.max(4, v * h);
      const x = i * (barW + gap);
      const y = (h - bh) / 2;
      waveCtx.beginPath();
      waveCtx.roundRect ? waveCtx.roundRect(x, y, barW, bh, Math.min(4, barW / 2)) : waveCtx.rect(x, y, barW, bh);
      waveCtx.fill();
    }
  }

  function show() {
    stage.hidden = false;
    document.body.style.overflow = "hidden"; // the page behind does not scroll
    setPhase("listening");
    setSubtitle("", "");
    document.getElementById("avatar-exit").focus();
    startMic();
    loop();
  }

  function hide() {
    stopSpeaking();
    stopMic();
    stage.hidden = true;
    document.body.style.overflow = "";
    cancelAnimationFrame(frame);
    frame = 0;
  }

  // Subtitles only show while someone is talking: hide them when the bot stops or starts thinking.
  function setPhase(phase) {
    figure.dataset.phase = phase;
    if (phase !== "speaking" && subtitle.dataset.kind === "bot") setSubtitle("", "");
    if (phase === "thinking") setSubtitle("", "");
  }

  function setSubtitle(speaker, text, kind = "") {
    if (!text) {
      subtitle.hidden = true; // sinks away (CSS transition)
      subtitle.dataset.kind = "";
      return;
    }
    const changed = subtitleText.textContent !== text || subtitle.hidden || subtitle.dataset.kind !== kind;
    const newLine = subtitle.hidden || subtitle.dataset.kind !== kind || kind === "bot";
    speakerLabel.textContent = speaker;
    subtitleText.textContent = text;
    subtitle.dataset.kind = kind;
    subtitle.hidden = false;
    if (changed && newLine) {
      // Each new line rises up from the bottom. (Live speech-recognition text just updates in place.)
      subtitle.className = `avatar-subtitle ${kind}`;
      void subtitle.offsetWidth; // restart the animation
      subtitle.className = `avatar-subtitle ${kind} rise`;
    }
  }

  function showUser(text) {
    setSubtitle("你：", text, "user");
  }

  function isOpen() {
    return !stage.hidden;
  }

  // Split into short subtitle lines at sentence punctuation; long sentences are cut at commas.
  function prepare(text) {
    const parts = text.match(/[^。！？!?；;\n]+[。！？!?；;]?/g) || [text];
    sentences = [];
    total = 0;
    for (const part of parts) {
      const pieces = part.length > 42 ? part.match(/[^，,、]+[，,、]?/g) || [part] : [part];
      for (const piece of pieces) {
        const line = piece.trim();
        if (!line) continue;
        total += line.length;
        sentences.push({ text: line, end: total });
      }
    }
  }

  function lineAt(charIndex) {
    return (sentences.find((s) => charIndex < s.end) || sentences[sentences.length - 1] || { text: "" }).text;
  }

  // OpenAI voice: route the <audio> element through the analyser to read its loudness.
  function playAudio(audio, text) {
    prepare(text);
    mode = "audio";
    audioEl = audio;
    if (audioCtx && audioCtx.state === "running") {
      try {
        audioCtx.createMediaElementSource(audio).connect(analyser);
      } catch {
        mode = "browser"; // analyser not available: simulate the mouth instead
      }
    } else {
      mode = "browser";
    }
    browserChar = 0;
    started = false; // subtitles start when the sound starts
    audio.addEventListener("playing", () => { started = true; }, { once: true });
  }

  let started = true;

  // Browser voice: no audio stream, so word boundaries drive the subtitles and mouth.
  function browserSpeech(utter, text) {
    prepare(text);
    mode = "browser";
    audioEl = null;
    browserChar = 0;
    browserPulse = performance.now();
    utter.addEventListener("boundary", (event) => {
      browserChar = event.charIndex || browserChar;
      browserPulse = performance.now();
    });
    setSubtitle("", lineAt(0), "bot");
  }

  function stopSpeaking() {
    mode = "none";
    audioEl = null;
  }

  function loop() {
    cancelAnimationFrame(frame);
    const tick = (now) => {
      let target = 0;
      if (mode === "audio" && audioEl && !audioEl.paused) {
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        for (const v of samples) sum += (v - 128) * (v - 128);
        const rms = Math.sqrt(sum / samples.length) / 128;
        target = Math.min(1, Math.max(0, (rms - 0.015) * 6));
        if (started && audioEl.duration > 0) {
          const index = Math.floor((audioEl.currentTime / audioEl.duration) * total);
          const line = lineAt(index);
          if (subtitleText.textContent !== line) setSubtitle("", line, "bot");
        }
      } else if (mode === "browser") {
        // Syllable-like rhythm, a little stronger right after each word boundary.
        const since = now - browserPulse;
        const wave = (Math.sin(now / 55) + Math.sin(now / 83 + 1.3)) / 4 + 0.5;
        target = since < 900 ? 0.25 + wave * 0.6 : wave * 0.35;
        const line = lineAt(browserChar);
        if (subtitleText.textContent !== line) setSubtitle("", line, "bot");
      }
      // Open fast, close a bit slower: looks more like real speech.
      openness += (target - openness) * (target > openness ? 0.55 : 0.3);
      drawMouth(openness);
      drawWave(now);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
  }

  function drawMouth(o) {
    const open = o > 0.06;
    mouthOpen.setAttribute("ry", (1.5 + o * 11).toFixed(2));
    mouthOpen.setAttribute("rx", (11 - o * 2.5).toFixed(2));
    tongue.setAttribute("cy", (3 + o * 5).toFixed(2));
    tongue.setAttribute("ry", (o * 4).toFixed(2));
    mouthOpen.style.opacity = open ? 1 : 0;
    tongue.style.opacity = open ? 1 : 0;
    mouthClosed.style.opacity = open ? 0 : 1;
  }

  return { unlock, show, hide, isOpen, setPhase, showUser, playAudio, browserSpeech, stopSpeaking, setSubtitle };
})();
