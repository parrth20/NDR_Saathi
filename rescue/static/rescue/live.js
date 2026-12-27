// Ops console behaviour, no framework:
// 1. Live regions: elements with data-live and an id are refreshed in place every
//    <body data-live-every="N"> seconds, by fetching this same page (skipped while you type).
// 2. Forms with data-ajax post in the background, show a toast, then refresh the regions.
// 3. The theme button switches light / dark and remembers it.
(function () {
  const everyMs = Number(document.body.dataset.liveEvery || 0) * 1000;

  function typing(el) {
    const a = document.activeElement;
    return a && el.contains(a) && a.matches("input, textarea, select") && a.value !== "";
  }

  async function refresh() {
    if (document.hidden) return;
    let r;
    try {
      r = await fetch(location.href, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
    } catch (e) { return; }
    if (!r.ok || r.redirected) return; // logged out or error: keep the page as it is
    const doc = new DOMParser().parseFromString(await r.text(), "text/html");
    document.querySelectorAll("[data-live][id]").forEach(function (el) {
      const fresh = doc.getElementById(el.id);
      if (fresh && !typing(el) && fresh.innerHTML !== el.innerHTML) el.innerHTML = fresh.innerHTML;
    });
    const stamp = document.getElementById("updated");
    if (stamp) stamp.textContent = "Updated " + new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }

  function toast(text, bad) {
    const t = document.createElement("div");
    t.className = "toast" + (bad ? " bad" : "");
    t.setAttribute("role", "status");
    t.textContent = text;
    document.body.appendChild(t);
    setTimeout(function () { t.classList.add("out"); }, 2200);
    setTimeout(function () { t.remove(); }, 2700);
  }

  document.addEventListener("submit", async function (e) {
    const form = e.target.closest("form[data-ajax]");
    if (!form) return;
    e.preventDefault();
    const button = e.submitter;
    const body = new FormData(form);
    if (button && button.name) body.append(button.name, button.value);
    form.querySelectorAll("button").forEach(function (b) { b.disabled = true; });
    try {
      const r = await fetch(form.getAttribute("action") || location.href, {
        method: "POST", body: body, credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      });
      toast(r.ok ? (button && button.dataset.done) || "Done" : "Not possible right now", !r.ok);
      if (r.ok) form.reset();
    } catch (err) {
      toast("Network problem, try again", true);
    }
    form.querySelectorAll("button").forEach(function (b) { b.disabled = false; });
    refresh();
  });

  document.addEventListener("click", function (e) {
    if (!e.target.closest("#theme")) return;
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    localStorage.setItem("theme", root.dataset.theme);
  });

  if (everyMs) setInterval(refresh, everyMs);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) refresh(); });
})();
