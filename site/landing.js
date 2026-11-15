"use strict";

function openLegacyWorkspace() {
  if (window.location.hash === "#workspace") {
    window.location.replace(
      new URL("workspace.html", window.location.href).href,
    );
  }
}
openLegacyWorkspace();
window.addEventListener("hashchange", openLegacyWorkspace);

const previews = {
  signal: [
    "THE SIGNAL / E5",
    "Requests timing out",
    "Trace evidence points to the email provider client.",
  ],
  change: [
    "RECENT CHANGE / E2",
    "A tighter timeout",
    "Deploy #102 changed the client timeout to 25 milliseconds.",
  ],
  finding: [
    "INVESTIGATION / REPORT",
    "Follow the connection",
    "The recorded report links the timeout change to failed requests.",
  ],
};
document.querySelectorAll("[data-preview]").forEach((button) =>
  button.addEventListener("click", () => {
    document.querySelectorAll("[data-preview]").forEach((b) => {
      b.classList.toggle("active", b === button);
      b.setAttribute("aria-pressed", String(b === button));
    });
    const content = previews[button.dataset.preview];
    ["preview-label", "preview-title", "preview-text"].forEach(
      (id, i) => (document.getElementById(id).textContent = content[i]),
    );
  }),
);
const downloadMenu = document.querySelector(".download-menu");
document.addEventListener("click", (event) => {
  if (!downloadMenu.contains(event.target)) downloadMenu.open = false;
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && downloadMenu.open) {
    downloadMenu.open = false;
    downloadMenu.querySelector("summary").focus();
  }
});
