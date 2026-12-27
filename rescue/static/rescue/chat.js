// Customer chat: shows your message at once ("sending..." until the server has it),
// a typing indicator while the bot works, and new messages as they arrive.
// Text is inserted with textContent, never innerHTML, so a message can't inject HTML.
(function () {
  const token = document.body.dataset.token;
  const api = "/api/chat/" + encodeURIComponent(token);
  const box = document.getElementById("messages");
  const typingEl = document.getElementById("typing");
  const form = document.getElementById("send");
  const input = document.getElementById("text");
  let shown = 0;
  const pending = []; // our bubbles not yet confirmed by the server
  let waitingSince = 0; // when we sent; the bot "types" until it answers (max 40 s)

  function newId() {
    return window.crypto && crypto.randomUUID ? crypto.randomUUID()
      : Date.now().toString(36) + Math.random().toString(36).slice(2);
  }

  function bubble(sender, text, extraClass) {
    const div = document.createElement("div");
    div.className = "bubble " + sender + (extraClass ? " " + extraClass : "");
    const body = document.createElement("span");
    body.textContent = text;
    div.appendChild(body);
    if (sender === "customer") {
      const tick = document.createElement("small");
      tick.className = "tick";
      tick.textContent = extraClass === "pending" ? "sending…" : "✓";
      div.appendChild(tick);
    }
    return div;
  }

  function scrollDown() { box.scrollTop = box.scrollHeight; }

  function setTyping(on) { typingEl.hidden = !on; if (on) scrollDown(); }

  async function load() {
    let r;
    try { r = await fetch(api, { headers: { Accept: "application/json" } }); } catch (e) { return; }
    if (!r.ok) return;
    const messages = (await r.json()).messages;
    for (const m of messages.slice(shown)) {
      if (m.sender === "customer" && pending.length) {
        const mine = pending.shift(); // server confirmed our oldest pending bubble
        mine.classList.remove("pending");
        mine.querySelector(".tick").textContent = "✓";
        continue;
      }
      box.insertBefore(bubble(m.sender, m.text), typingEl);
      if (m.sender !== "customer") waitingSince = 0;
    }
    if (messages.length > shown) { shown = messages.length; scrollDown(); }
    setTyping(waitingSince && Date.now() - waitingSince < 40000);
  }

  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    const mine = bubble("customer", text, "pending");
    box.insertBefore(mine, typingEl);
    pending.push(mine);
    waitingSince = Date.now();
    setTyping(true);
    let r;
    try {
      r = await fetch(api + "/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text, client_msg_id: newId() }),
      });
    } catch (err) { r = null; }
    if (!r || !r.ok) {
      pending.splice(pending.indexOf(mine), 1);
      mine.classList.add("failed");
      mine.querySelector(".tick").textContent = r && r.status === 429 ? "too fast, wait a minute" : "not sent";
      waitingSince = 0;
      setTyping(false);
      return;
    }
    setTimeout(load, 500);
    setTimeout(load, 1500);
  });

  load();
  setInterval(load, 3000);
})();
