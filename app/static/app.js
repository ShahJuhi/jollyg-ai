// Turns the plain form into a conversation: answers are appended to the thread
// instead of reloading the page. Without JavaScript the form still posts to /ask.

const thread = document.getElementById("thread");
const composer = document.getElementById("composer");
const box = document.getElementById("question");
const askButton = document.getElementById("ask");

function grow() {
  box.style.height = "auto";
  box.style.height = Math.min(box.scrollHeight, 192) + "px";
}

box.addEventListener("input", grow);

// Enter asks, Shift+Enter starts a new line
box.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    composer.requestSubmit();
  }
});

document.querySelectorAll(".example").forEach((btn) => {
  btn.addEventListener("click", () => {
    box.value = btn.textContent.trim();
    composer.requestSubmit();
  });
});

function message(side, who) {
  const msg = document.createElement("div");
  msg.className = `msg from-${side}`;
  const label = document.createElement("p");
  label.className = "who";
  label.textContent = who;
  msg.append(label);
  return msg;
}

// Same shape as _exchange.html, so the swap to the real answer doesn't jump
function pendingExchange(question) {
  const article = document.createElement("article");
  article.className = "exchange";

  const mine = message("you", "You");
  const bubble = document.createElement("p");
  bubble.className = "bubble";
  bubble.textContent = question;
  mine.append(bubble);

  const reply = message("jollyg", "JollyG AI");
  const mark = document.createElement("span");
  mark.className = "mark";
  mark.setAttribute("aria-hidden", "true");
  mark.textContent = "J";
  reply.firstChild.prepend(mark);
  const wait = document.createElement("p");
  wait.className = "pending";
  wait.textContent = "Reading the authorities\u2026";
  reply.append(wait);

  article.append(mine, reply);
  return article;
}

composer.addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = box.value.trim();
  if (question.length < 3) return;

  document.getElementById("opening")?.remove();
  const placeholder = pendingExchange(question);
  thread.append(placeholder);
  placeholder.scrollIntoView({ block: "start" });

  const data = new FormData(composer);
  box.value = "";
  grow();
  askButton.disabled = true;

  try {
    const res = await fetch("/ask/fragment", { method: "POST", body: data });
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    placeholder.outerHTML = await res.text();
  } catch (err) {
    const wait = placeholder.querySelector(".pending");
    wait.className = "warning";
    wait.textContent = `No answer: ${err.message}. Check that the server is still running, then ask again.`;
  } finally {
    askButton.disabled = false;
    box.focus();
  }
});

// Clicking a citation number opens that source under the answer and marks it for a moment
thread.addEventListener("click", (e) => {
  const link = e.target.closest(".cite");
  if (!link) return;
  const note = document.getElementById(link.dataset.note);
  if (!note) return;
  e.preventDefault();
  note.querySelector("details").open = true;
  note.scrollIntoView({ block: "nearest", behavior: "smooth" });
  note.classList.remove("flash");
  void note.offsetWidth;  // restart the highlight if it is clicked twice
  note.classList.add("flash");
  setTimeout(() => note.classList.remove("flash"), 1400);
});
