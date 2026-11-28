// Phone AR page: /ar/<design_id> (or ar.html?id=<design_id>).
// <model-viewer> with Scene Viewer (Android) and Quick Look (iOS, USDZ generated on the phone from the
// GLB). WebXR is left out (plan section 8). ar-scale="fixed" keeps the splint at true size.
import "@google/model-viewer";
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";

const fromPath = location.pathname.match(/\/ar\/([A-Za-z0-9_-]{1,64})/)?.[1];
const fromQuery = new URLSearchParams(location.search).get("id");
const id = fromPath ?? (fromQuery && /^[A-Za-z0-9_-]{1,64}$/.test(fromQuery) ? fromQuery : null);

const root = document.getElementById("ar")!;
document.body.style.cssText =
  "margin:0;background:#0A0C0F;color:#E6E8EB;font-family:'IBM Plex Sans',system-ui,sans-serif";

if (!id) {
  root.innerHTML = "<p style='padding:24px;font-size:22px'>No splint id in the link.</p>";
} else {
  const mv = document.createElement("model-viewer");
  mv.setAttribute("src", `/api/designs/${id}/shell.glb`);
  mv.setAttribute("alt", "Castless splint at real scale");
  mv.setAttribute("ar", "");
  mv.setAttribute("ar-modes", "scene-viewer quick-look");
  mv.setAttribute("ar-scale", "fixed");
  mv.setAttribute("camera-controls", "");
  mv.setAttribute("auto-rotate", "");
  mv.setAttribute("shadow-intensity", "0");
  mv.style.cssText = "width:100vw;height:100vh;background:#0E1116";
  const btn = document.createElement("button");
  btn.slot = "ar-button";
  btn.textContent = "View on your table";
  btn.style.cssText =
    "position:absolute;bottom:28px;left:50%;transform:translateX(-50%);font:inherit;font-size:22px;" +
    "padding:14px 26px;border:none;border-radius:6px;background:#2F74E0;color:#FFFFFF;font-weight:500";
  mv.appendChild(btn);
  const note = document.createElement("div");
  note.textContent = "True size. It places the splint; it does not track your arm.";
  note.style.cssText = "position:absolute;top:16px;left:16px;right:16px;font-size:18px;color:#A3ABB6";
  root.append(mv, note);
}
