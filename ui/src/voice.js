// The microphone button. Speech becomes text in the question box; the officer reads it and presses Ask.
import { api, btn, errorText, h, toast } from "./api.js";
import { icon } from "./icons.js";
import { longNumber, RATE, wav } from "./sound.js";
import { lang, t } from "./strings.js";

const LONGEST = 30;       // seconds the model hears at once

export function voiceButton(base, box, app) {
  const say = h("p", { class: "voice-note caption-1", role: "status", hidden: true });
  const note = (text) => { say.textContent = text; say.hidden = !text; };
  const b = btn("", () => (recorder ? recorder.stop() : start()), { kind: "btn-icon mic" });
  const show = (name, label) => { b.replaceChildren(icon(name)); b.ariaLabel = b.title = t(label); b.classList.toggle("on", name === "stop"); };
  let recorder = null, left = false, clock, asking = false;

  async function start() {
    if (asking) return;
    asking = true;
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } }); }
    catch (e) { return toast(t(e.name === "NotFoundError" ? "voiceNoMic" : "voiceBlocked")); }
    finally { asking = false; }
    const off = () => stream.getTracks().forEach((x) => x.stop());
    if (left) return off();
    const parts = [], from = Date.now();
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (e) => parts.push(e.data);
    recorder.onstop = () => { off(); clearInterval(clock); recorder = null; show("mic", "voice"); note(""); if (!left) write(new Blob(parts)); };
    recorder.start();
    show("stop", "voiceStop");
    const tick = () => { const s = Math.floor((Date.now() - from) / 1000); note(t("voiceOn", { s, max: LONGEST })); if (s >= LONGEST) recorder?.stop(); };
    clock = setInterval(tick, 250); tick();
  }
  async function write(blob) {
    b.disabled = true; note(t("voiceWait"));
    try {
      const sound = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await blob.arrayBuffer());
      const form = new FormData();
      form.append("lang", lang);
      form.append("file", new Blob([wav(sound.getChannelData(0).subarray(0, LONGEST * RATE))]), "speech.wav");
      const { text } = await api(`${base}/speech`, { form });
      if (left) return;
      box.value = `${box.value.trim()} ${text}`.trim().slice(0, box.maxLength);
      box.focus();
      const number = longNumber(box.value);
      if (number) box.setSelectionRange(...number);
      note(t(number ? "voiceNumber" : "voiceCheck"));
    } catch (e) { note(""); if (e.status !== 401 && !left) toast(e.status || e.message === "network" ? errorText(e) : t("e.not_heard")); }
    finally { b.disabled = false; }
  }
  app.onLeave(() => { left = true; clearInterval(clock); if (recorder?.state === "recording") recorder.stop(); });
  show("mic", "voice");
  return { button: b, note: say, clear: () => note("") };
}
