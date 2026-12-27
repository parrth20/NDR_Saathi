// Customer chat: poll for new messages, send with a unique id so a double tap is handled once.
// Text is inserted with textContent, never innerHTML, so a message can't inject HTML.
(function () {
  const token = document.body.dataset.token;
  const api = "/api/chat/" + encodeURIComponent(token);
  const box = document.getElementById("messages");
  const form = document.getElementById("send");
  const input = document.getElementById("text");
  let shown = 0;

  function newId() {
    return window.crypto && crypto.randomUUID ? crypto.randomUUID()
      : Date.now().toString(36) + Math.random().toString(36).slice(2);
  }

  async function load() {
    const r = await fetch(api, { headers: { Accept: "application/json" } });
    if (!r.ok) return;
    const messages = (await r.json()).messages;
    for (const m of messages.slice(shown)) {
      const div = document.createElement("div");
      div.className = "bubble " + m.sender;
      div.textContent = m.text;
      box.appendChild(div);
    }
    if (messages.length > shown) {
      shown = messages.length;
      box.scrollTop = box.scrollHeight;
    }
  }

  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    const r = await fetch(api + "/messages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text, client_msg_id: newId() }),
    });
    if (r.status === 429) alert("Too many messages. Please wait a minute.");
    setTimeout(load, 800);
    setTimeout(load, 2500);
  });

  load();
  setInterval(load, 4000);
})();
