"""/upload: a phone page for sending a Record3D export to the laptop over Wi-Fi (no cable).

The upload becomes the recording that "Start scan" replays (``as_recording=true``), so a scan
recorded before the demo plays back live on the big screen.
"""
from __future__ import annotations

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Castless · send a scan</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; background: #0a0c0f; color: #e6e8eb; font: 17px/1.5 system-ui, -apple-system, sans-serif; }
  main { max-width: 32rem; margin: 0 auto; padding: 1.5rem 1.2rem 3rem; }
  h1 { font-size: 1.35rem; margin: 0 0 0.3rem; font-weight: 600; }
  p, li { color: #a3abb6; }
  ol { padding-left: 1.2rem; margin: 0.4rem 0 1.2rem; }
  .card { background: #13161b; border: 1px solid #252a32; border-radius: 10px; padding: 1rem; margin: 1rem 0; }
  label.choice { display: flex; gap: 0.6rem; align-items: center; padding: 0.5rem 0; color: #e6e8eb; }
  input[type=file] { width: 100%; color: #e6e8eb; font-size: 1rem; }
  button { width: 100%; margin-top: 1rem; padding: 0.9rem; font-size: 1.05rem; font-weight: 600; color: #fff;
           background: #2f74e0; border: none; border-radius: 8px; }
  button:disabled { opacity: 0.45; }
  .bar { height: 6px; background: #353c46; border-radius: 3px; overflow: hidden; margin-top: 1rem; }
  .bar i { display: block; height: 100%; width: 0; background: #2f74e0; transition: width 0.2s; }
  #msg { margin-top: 0.8rem; min-height: 1.5em; }
  .ok { color: #2bb184; } .err { color: #e8692a; }
</style>
</head>
<body>
<main>
  <h1>Send a scan to the laptop</h1>
  <p>No cable needed: this goes over Wi-Fi.</p>
  <ol>
    <li>Record the arm (palm down, sweep elbow to knuckles, then both sides) in <b>Stray Scanner</b> (free)
      or Record3D.</li>
    <li><b>Stray Scanner:</b> open the <b>Files</b> app, go to <b>On My iPhone &gt; Stray Scanner</b>, long-press
      the recording's folder and tap <b>Compress</b>. That makes a .zip.<br>
      <b>Record3D:</b> export the recording as <b>.r3d</b> and save it to Files.</li>
    <li>Pick the .zip or .r3d below and tap Send.</li>
  </ol>
  <div class="card">
    <input id="file" type="file" accept=".zip,.r3d,application/zip">
    <label class="choice"><input type="radio" name="label" value="A" checked> First scan (the arm today)</label>
    <label class="choice"><input type="radio" name="label" value="B"> Rescan (the same arm later / swollen)</label>
    <button id="send" disabled>Send to laptop</button>
    <div class="bar"><i id="bar"></i></div>
    <div id="msg"></div>
  </div>
</main>
<script>
const file = document.getElementById("file"), send = document.getElementById("send");
const want = new URLSearchParams(location.search).get("label");  // the Rescan step's QR asks for B
if (want === "B" || want === "A") document.querySelector(`input[name=label][value=${want}]`).checked = true;
const bar = document.getElementById("bar"), msg = document.getElementById("msg");
const say = (t, cls) => { msg.textContent = t; msg.className = cls || ""; };
file.onchange = () => {
  const f = file.files[0];
  send.disabled = !f;
  const n = f ? f.name.toLowerCase() : "";
  if (f && !n.endsWith(".r3d") && !n.endsWith(".zip")) { say("Pick the Stray Scanner .zip or a Record3D .r3d.", "err"); send.disabled = true; }
  else say(f ? f.name + " (" + (f.size / 1e6).toFixed(0) + " MB)" : "");
};
send.onclick = async () => {
  const f = file.files[0];
  if (!f) { say("Pick the .zip or .r3d first.", "err"); return; }
  send.disabled = true;
  let sid;
  try { sid = (await (await fetch("/api/sessions/current")).json()).id; }
  catch (e) { say("Cannot reach the laptop. Same Wi-Fi?", "err"); send.disabled = false; return; }
  const label = document.querySelector("input[name=label]:checked").value;
  const fd = new FormData(); fd.append("file", f, f.name);
  const x = new XMLHttpRequest();
  x.open("POST", "/api/sessions/" + encodeURIComponent(sid) + "/scans/import?as_recording=true&label=" + label);
  x.upload.onprogress = (e) => { if (e.lengthComputable) { bar.style.width = (100 * e.loaded / e.total).toFixed(0) + "%";
    say(e.loaded < e.total ? "Sending… " + (100 * e.loaded / e.total).toFixed(0) + "%" : "Checking the scan…"); } };
  x.onload = () => {
    if (x.status === 200) { bar.style.width = "100%"; say("Done. On the laptop, press Start scan to play it.", "ok"); }
    else { let d = ""; try { d = JSON.parse(x.responseText).detail; } catch (e) {} say("Upload failed: " + (d || x.status), "err"); }
    send.disabled = false;
  };
  x.onerror = () => { say("Upload interrupted. Check the Wi-Fi and try again.", "err"); send.disabled = false; };
  x.send(fd);
  say("Sending…");
};
</script>
</body>
</html>
"""
