// Runs before first paint so a saved dark theme does not flash light.
try {
  if (localStorage.getItem("pager-theme") === "dark") document.documentElement.dataset.theme = "dark";
} catch (e) {
  /* storage blocked: stay light */
}
