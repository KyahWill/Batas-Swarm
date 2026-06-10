const storageKeys = {
  users: "orchestrator.users",
  currentUser: "orchestrator.currentUser",
  chats: "orchestrator.chats",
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

function getUsers() {
  return readJson(storageKeys.users, []);
}

function saveUsers(users) {
  writeJson(storageKeys.users, users);
}

function getCurrentUser() {
  return readJson(storageKeys.currentUser, null);
}

function setCurrentUser(user) {
  writeJson(storageKeys.currentUser, user);
}

function clearCurrentUser() {
  window.localStorage.removeItem(storageKeys.currentUser);
}

function getChats() {
  return readJson(storageKeys.chats, {});
}

function saveChats(chats) {
  writeJson(storageKeys.chats, chats);
}

function normalizeEmail(email) {
  return email.trim().toLowerCase();
}

function createUser({ name, email, password }) {
  const users = getUsers();
  const normalizedEmail = normalizeEmail(email);

  if (users.some((user) => user.email === normalizedEmail)) {
    return { ok: false, message: "An account with that email already exists." };
  }

  const user = {
    id: crypto.randomUUID(),
    name: name.trim(),
    email: normalizedEmail,
    password,
    createdAt: new Date().toISOString(),
  };

  users.push(user);
  saveUsers(users);
  setCurrentUser({ id: user.id, name: user.name, email: user.email });
  return { ok: true, user };
}

function signIn({ email, password }) {
  const normalizedEmail = normalizeEmail(email);
  const user = getUsers().find(
    (candidate) =>
      candidate.email === normalizedEmail && candidate.password === password,
  );

  if (!user) {
    return { ok: false, message: "Incorrect email or password." };
  }

  setCurrentUser({ id: user.id, name: user.name, email: user.email });
  return { ok: true, user };
}

function signOut() {
  clearCurrentUser();
  window.location.href = "/signin";
}

function requireAuth() {
  const user = getCurrentUser();
  if (!user) {
    window.location.href = "/signin";
    return null;
  }
  return user;
}

function redirectAuthenticatedUser() {
  if (getCurrentUser()) {
    window.location.href = "/chat";
  }
}

function setFeedback(node, message, state) {
  node.textContent = message;
  if (state) {
    node.dataset.state = state;
  } else {
    delete node.dataset.state;
  }
}

function getChatHistory(userId) {
  const chats = getChats();
  return chats[userId] || [];
}

function saveChatHistory(userId, messages) {
  const chats = getChats();
  chats[userId] = messages;
  saveChats(chats);
}

function sessionStorageKey(userId) {
  return `orchestrator.session.${userId}`;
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

async function requestAssistantReply(userId, content) {
  const sessionKey = sessionStorageKey(userId);
  const sessionId = window.localStorage.getItem(sessionKey);

  let data;
  if (sessionId) {
    try {
      data = await postJson(`/inquiry/${sessionId}/turns`, { utterance: content });
    } catch (error) {
      if (error.status !== 404) {
        throw error;
      }
      // Stale session (server restarted); start a fresh inquiry.
      window.localStorage.removeItem(sessionKey);
      data = await postJson("/inquiry", { utterance: content });
    }
  } else {
    data = await postJson("/inquiry", { utterance: content });
  }

  window.localStorage.setItem(sessionKey, data.session_id);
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

function seedConversation(user) {
  const history = getChatHistory(user.id);
  if (history.length > 0) {
    return history;
  }

  const seeded = [
    {
      role: "assistant",
      content: `Welcome, ${user.name}. I can share general legal information about Philippine labor and consumer protection matters. This is information, not legal advice — for advice, consult a licensed lawyer (PAO and IBP chapters offer free legal aid). Tell me about your situation in English, Filipino, or Taglish.`,
      createdAt: new Date().toISOString(),
    },
  ];

  saveChatHistory(user.id, seeded);
  return seeded;
}

function initSignUpPage() {
  redirectAuthenticatedUser();

  const form = document.querySelector("#signup-form");
  const feedback = document.querySelector("#signup-feedback");

  form.addEventListener("submit", (event) => {
    event.preventDefault();

    const formData = new FormData(form);
    const name = String(formData.get("name") || "").trim();
    const email = String(formData.get("email") || "").trim();
    const password = String(formData.get("password") || "");
    const confirmPassword = String(formData.get("confirmPassword") || "");

    if (!name || !email || !password) {
      setFeedback(feedback, "All fields are required.", "error");
      return;
    }

    if (password.length < 8) {
      setFeedback(feedback, "Password must be at least 8 characters.", "error");
      return;
    }

    if (password !== confirmPassword) {
      setFeedback(feedback, "Passwords do not match.", "error");
      return;
    }

    const result = createUser({ name, email, password });
    if (!result.ok) {
      setFeedback(feedback, result.message, "error");
      return;
    }

    setFeedback(feedback, "Account created. Redirecting to chat...", "success");
    window.setTimeout(() => {
      window.location.href = "/chat";
    }, 500);
  });
}

function initSignInPage() {
  redirectAuthenticatedUser();

  const form = document.querySelector("#signin-form");
  const feedback = document.querySelector("#signin-feedback");

  form.addEventListener("submit", (event) => {
    event.preventDefault();

    const formData = new FormData(form);
    const email = String(formData.get("email") || "").trim();
    const password = String(formData.get("password") || "");

    const result = signIn({ email, password });
    if (!result.ok) {
      setFeedback(feedback, result.message, "error");
      return;
    }

    setFeedback(feedback, "Signed in. Redirecting to chat...", "success");
    window.setTimeout(() => {
      window.location.href = "/chat";
    }, 400);
  });
}

function initIndexPage() {
  const currentUser = getCurrentUser();
  if (!currentUser) {
    return;
  }

  const actions = document.querySelector(".topbar-actions");
  const heroActions = document.querySelector(".hero-actions");

  actions.innerHTML = `
    <span class="link-chip">${currentUser.name}</span>
    <a class="button button-primary" href="/chat">Open chat</a>
  `;

  heroActions.innerHTML = `
    <a class="button button-primary" href="/chat">Continue to workspace</a>
    <button id="landing-logout" class="button button-secondary" type="button">Log out</button>
  `;

  document.querySelector("#landing-logout").addEventListener("click", signOut);
}

function initChatPage() {
  const user = requireAuth();
  if (!user) {
    return;
  }

  const nameNode = document.querySelector("#chat-user-name");
  const emailNode = document.querySelector("#chat-user-email");
  const messagesNode = document.querySelector("#chat-messages");
  const form = document.querySelector("#chat-form");
  const textarea = document.querySelector("#chat-input");
  const logoutButton = document.querySelector("#logout-button");
  const promptButtons = document.querySelectorAll("[data-prompt]");

  nameNode.textContent = user.name;
  emailNode.textContent = user.email;

  let messages = seedConversation(user);
  renderMessages(messagesNode, messages);
  autosizeTextarea(textarea);

  logoutButton.addEventListener("click", signOut);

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
    saveChatHistory(user.id, messages);
    renderMessages(messagesNode, messages);

    textarea.value = "";
    autosizeTextarea(textarea);
    textarea.disabled = true;
    form.querySelector("button[type='submit']").disabled = true;

    let assistantContent;
    try {
      const data = await requestAssistantReply(user.id, content);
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
    saveChatHistory(user.id, messages);
    renderMessages(messagesNode, messages);
    textarea.disabled = false;
    form.querySelector("button[type='submit']").disabled = false;
    textarea.focus();
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;

  if (page === "index") {
    initIndexPage();
  } else if (page === "signin") {
    initSignInPage();
  } else if (page === "signup") {
    initSignUpPage();
  } else if (page === "chat") {
    initChatPage();
  }
});
