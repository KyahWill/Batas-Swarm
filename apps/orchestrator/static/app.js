const storageKeys = {
  chat: "orchestrator.chat",
  session: "orchestrator.session",
};

function readJson(key, fallback) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key, value) {
  window.localStorage.setItem(key, JSON.stringify(value));
}

function getChatHistory() {
  return readJson(storageKeys.chat, []);
}

function saveChatHistory(messages) {
  writeJson(storageKeys.chat, messages);
}

function clearInquiry() {
  window.localStorage.removeItem(storageKeys.chat);
  window.localStorage.removeItem(storageKeys.session);
}

async function postJson(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = new Error(`Request failed with status ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function requestAssistantReply(content) {
  const sessionId = window.localStorage.getItem(storageKeys.session);

  let data;
  if (sessionId) {
    try {
      data = await postJson(`/inquiry/${sessionId}/turns`, { utterance: content });
    } catch (error) {
      if (error.status !== 404) {
        throw error;
      }
      // Stale session (server restarted); start a fresh inquiry.
      window.localStorage.removeItem(storageKeys.session);
      data = await postJson("/inquiry", { utterance: content });
    }
  } else {
    data = await postJson("/inquiry", { utterance: content });
  }

  window.localStorage.setItem(storageKeys.session, data.session_id);
  return data;
}

function updatePhaseBadge(phase) {
  const badge = document.querySelector(".chat-badge");
  if (badge && phase) {
    badge.textContent = `Phase: ${phase.replace(/_/g, " ")}`;
  }
}

function formatTimestamp(date) {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

function renderMessages(container, messages) {
  container.innerHTML = "";

  messages.forEach((message) => {
    const article = document.createElement("article");
    article.className = `message message-${message.role}`;

    const meta = document.createElement("span");
    meta.className = "message-meta";
    meta.textContent = `${message.role} • ${formatTimestamp(new Date(message.createdAt))}`;

    const body = document.createElement("div");
    body.textContent = message.content;

    article.append(meta, body);
    container.append(article);
  });

  container.scrollTop = container.scrollHeight;
}

function autosizeTextarea(textarea) {
  textarea.style.height = "0px";
  textarea.style.height = `${Math.min(textarea.scrollHeight, 180)}px`;
}

function seedConversation() {
  const history = getChatHistory();
  if (history.length > 0) {
    return history;
  }

  const seeded = [
    {
      role: "assistant",
      content:
        "Welcome. I can share general legal information about Philippine labor and consumer protection matters. This is information, not legal advice — for advice, consult a licensed lawyer (PAO and IBP chapters offer free legal aid). Tell me about your situation in English, Filipino, or Taglish.",
      createdAt: new Date().toISOString(),
    },
  ];

  saveChatHistory(seeded);
  return seeded;
}

function initChatPage() {
  const messagesNode = document.querySelector("#chat-messages");
  const form = document.querySelector("#chat-form");
  const textarea = document.querySelector("#chat-input");
  const newInquiryButton = document.querySelector("#new-inquiry-button");
  const promptButtons = document.querySelectorAll("[data-prompt]");
  const promptList = document.querySelector(".prompt-list");

  let messages = seedConversation();

  function refresh() {
    renderMessages(messagesNode, messages);
    if (promptList) {
      promptList.classList.toggle(
        "is-hidden",
        messages.some((message) => message.role === "user"),
      );
    }
  }

  refresh();
  autosizeTextarea(textarea);

  newInquiryButton.addEventListener("click", () => {
    clearInquiry();
    messages = seedConversation();
    refresh();
    updatePhaseBadge("intake");
    textarea.focus();
  });

  textarea.addEventListener("input", () => {
    autosizeTextarea(textarea);
  });

  promptButtons.forEach((button) => {
    button.addEventListener("click", () => {
      textarea.value = button.dataset.prompt || "";
      autosizeTextarea(textarea);
      textarea.focus();
    });
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const content = textarea.value.trim();
    if (!content) {
      return;
    }

    const userMessage = {
      role: "user",
      content,
      createdAt: new Date().toISOString(),
    };

    messages = [...messages, userMessage];
    saveChatHistory(messages);
    refresh();

    textarea.value = "";
    autosizeTextarea(textarea);
    textarea.disabled = true;
    form.querySelector("button[type='submit']").disabled = true;

    let assistantContent;
    try {
      const data = await requestAssistantReply(content);
      assistantContent = data.reply;
      updatePhaseBadge(data.phase);
    } catch (error) {
      assistantContent =
        error.status === 503
          ? "The model backend is not configured. Set DASHSCOPE_API_KEY in apps/orchestrator/.env and restart the server."
          : "Something went wrong reaching the orchestrator. Please try again.";
    }

    const assistantMessage = {
      role: "assistant",
      content: assistantContent,
      createdAt: new Date().toISOString(),
    };

    messages = [...messages, assistantMessage];
    saveChatHistory(messages);
    refresh();
    textarea.disabled = false;
    form.querySelector("button[type='submit']").disabled = false;
    textarea.focus();
  });
}

document.addEventListener("DOMContentLoaded", () => {
  if (document.body.dataset.page === "chat") {
    initChatPage();
  }
});
