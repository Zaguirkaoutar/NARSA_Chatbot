const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const TOKEN_KEY = "narsa_admin_token";

export function getToken() {
  return sessionStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(token) {
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_KEY);
  }
}

async function request(path, options = {}) {
  const token = getToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });
  if (!response.ok) {
    let detail = `Erreur HTTP ${response.status}`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // Keep generic HTTP error message.
    }
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("text/csv")) {
    return response.blob();
  }
  return response.json();
}

export function loginAdmin(identifier, password) {
  return request("/auth/login", {
    method: "POST",
    body: JSON.stringify({ identifier, password }),
  });
}

export function fetchMe() {
  return request("/auth/me");
}

export function fetchStats() {
  return request("/admin/api/stats");
}

export function fetchUsers(params = {}) {
  const qs = new URLSearchParams(params).toString();
  return request(`/admin/api/users${qs ? `?${qs}` : ""}`);
}

export function updateUser(userId, payload) {
  return request(`/admin/api/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function fetchConversations(params = {}) {
  const qs = new URLSearchParams(params).toString();
  return request(`/admin/api/conversations${qs ? `?${qs}` : ""}`);
}

export function fetchConversationDetail(sessionId) {
  return request(`/admin/api/conversations/${encodeURIComponent(sessionId)}`);
}

export function deleteConversation(sessionId) {
  return request(`/admin/api/conversations/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
}

export function fetchFeedbacks(params = {}) {
  const qs = new URLSearchParams(params).toString();
  return request(`/admin/api/feedbacks${qs ? `?${qs}` : ""}`);
}

export function fetchFaqList(params = {}) {
  const qs = new URLSearchParams(params).toString();
  return request(`/admin/api/faq${qs ? `?${qs}` : ""}`);
}

export function createFaq(payload) {
  return request("/admin/api/faq", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateFaq(faqId, payload) {
  return request(`/admin/api/faq/${faqId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function deleteFaq(faqId) {
  return request(`/admin/api/faq/${faqId}`, { method: "DELETE" });
}

export function fetchAuditLogs(params = {}) {
  const qs = new URLSearchParams(params).toString();
  return request(`/admin/api/audit-logs${qs ? `?${qs}` : ""}`);
}

export function exportConversationsCsv() {
  return request("/admin/api/export/conversations");
}
