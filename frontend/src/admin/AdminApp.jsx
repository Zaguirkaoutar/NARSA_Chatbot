import { useCallback, useEffect, useState } from "react";
import {
  createFaq,
  deleteConversation,
  deleteFaq,
  exportConversationsCsv,
  fetchAuditLogs,
  fetchConversationDetail,
  fetchConversations,
  fetchFaqList,
  fetchFeedbacks,
  fetchMe,
  fetchStats,
  fetchUsers,
  getToken,
  loginAdmin,
  setToken,
  updateFaq,
  updateUser,
} from "./adminApi.js";

const TABS = [
  { id: "dashboard", label: "Tableau de bord" },
  { id: "conversations", label: "Conversations" },
  { id: "users", label: "Utilisateurs" },
  { id: "feedbacks", label: "Feedbacks" },
  { id: "faq", label: "FAQ" },
  { id: "audit", label: "Journal d'audit" },
];

function formatDate(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString("fr-FR");
}

function LoginScreen({ onAuthenticated }) {
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const data = await loginAdmin(identifier, password);
      if (!["admin", "supervisor"].includes(data.user.role)) {
        setError("Accès refusé : compte administrateur ou superviseur requis.");
        return;
      }
      setToken(data.access_token);
      onAuthenticated(data.user);
    } catch (err) {
      setError(err.message || "Échec de connexion.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-shell">
      <form className="login-card" onSubmit={handleSubmit}>
        <h1>NARSA Back-office</h1>
        <p>Espace sécurisé d'administration et de supervision du chatbot.</p>
        {error && <div className="alert-error">{error}</div>}
        <div className="form-field">
          <label htmlFor="identifier">Identifiant ou email</label>
          <input
            id="identifier"
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            required
            autoComplete="username"
          />
        </div>
        <div className="form-field">
          <label htmlFor="password">Mot de passe</label>
          <input
            id="password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoComplete="current-password"
          />
        </div>
        <button className="btn btn-block" type="submit" disabled={loading}>
          {loading ? "Connexion..." : "Se connecter"}
        </button>
      </form>
    </div>
  );
}

function DistributionBars({ data }) {
  const entries = Object.entries(data || {});
  if (!entries.length) {
    return <p className="kpi-sub">Aucune donnée disponible.</p>;
  }
  const max = Math.max(...entries.map(([, v]) => v), 1);
  return (
    <div>
      {entries.map(([label, value]) => (
        <div className="bar-row" key={label}>
          <span className="bar-label">{label}</span>
          <div className="bar-track">
            <div
              className="bar-fill"
              style={{ width: `${Math.round((value / max) * 100)}%` }}
            />
          </div>
          <strong>{value}</strong>
        </div>
      ))}
    </div>
  );
}

function DashboardTab({ stats }) {
  if (!stats) return <div className="panel">Chargement des statistiques...</div>;
  return (
    <>
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Conversations</div>
          <div className="kpi-value">{stats.total_conversations}</div>
          <div className="kpi-sub">
            {stats.active_conversations} actives · {stats.expired_conversations} expirées
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Messages échangés</div>
          <div className="kpi-value">{stats.total_messages}</div>
          <div className="kpi-sub">
            {stats.user_messages} usagers · {stats.assistant_messages} assistant
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Utilisateurs</div>
          <div className="kpi-value">{stats.total_users}</div>
          <div className="kpi-sub">{stats.active_users} comptes actifs</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Satisfaction moyenne</div>
          <div className="kpi-value">{stats.avg_rating}/5</div>
          <div className="kpi-sub">{stats.total_feedbacks} avis enregistrés</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Latence moyenne IA</div>
          <div className="kpi-value">{stats.avg_response_time_ms} ms</div>
          <div className="kpi-sub">Fallback : {stats.fallback_rate_pct}%</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">FAQ validées</div>
          <div className="kpi-value">{stats.validated_faq}</div>
          <div className="kpi-sub">sur {stats.total_faq} entrées</div>
        </div>
      </div>

      <div className="two-col">
        <div className="panel">
          <div className="panel-header">
            <h2>Répartition par langue</h2>
          </div>
          <DistributionBars data={stats.language_distribution} />
        </div>
        <div className="panel">
          <div className="panel-header">
            <h2>Distribution des notes</h2>
          </div>
          <DistributionBars data={stats.rating_distribution} />
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <h2>Activité journalière (14 derniers jours)</h2>
        </div>
        <DistributionBars
          data={Object.fromEntries(
            (stats.daily_messages || []).map((d) => [d.date, d.count])
          )}
        />
      </div>
    </>
  );
}

function ConversationsTab({ isAdmin, onAuthError }) {
  const [data, setData] = useState({ items: [], total: 0 });
  const [search, setSearch] = useState("");
  const [language, setLanguage] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState("");
  const limit = 20;

  const load = useCallback(async () => {
    setError("");
    try {
      const params = { limit, offset };
      if (search.trim()) params.search = search.trim();
      if (language) params.language = language;
      if (statusFilter) params.status = statusFilter;
      setData(await fetchConversations(params));
    } catch (err) {
      if (err.status === 401) return onAuthError();
      setError(err.message);
    }
  }, [search, language, statusFilter, offset, onAuthError]);

  useEffect(() => {
    load();
  }, [load]);

  async function openDetail(sessionId) {
    try {
      setDetail(await fetchConversationDetail(sessionId));
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(sessionId) {
    if (!confirm(`Supprimer la conversation ${sessionId} ?`)) return;
    try {
      await deleteConversation(sessionId);
      setDetail(null);
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleExport() {
    try {
      const blob = await exportConversationsCsv();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "narsa_conversations_export.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <div className="panel">
        <div className="panel-header">
          <h2>Conversations ({data.total})</h2>
          <div className="toolbar">
            <input
              placeholder="Rechercher..."
              value={search}
              onChange={(e) => {
                setOffset(0);
                setSearch(e.target.value);
              }}
            />
            <select
              value={language}
              onChange={(e) => {
                setOffset(0);
                setLanguage(e.target.value);
              }}
            >
              <option value="">Toutes langues</option>
              <option value="fr">FR</option>
              <option value="ar">AR</option>
              <option value="darija">Darija</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => {
                setOffset(0);
                setStatusFilter(e.target.value);
              }}
            >
              <option value="">Tous statuts</option>
              <option value="active">Active</option>
              <option value="expired">Expirée</option>
              <option value="closed">Clôturée</option>
            </select>
            {isAdmin && (
              <button className="btn btn-secondary" onClick={handleExport}>
                Exporter CSV
              </button>
            )}
          </div>
        </div>
        {error && <div className="alert-error">{error}</div>}
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Session</th>
                <th>Langue</th>
                <th>Statut</th>
                <th>Messages</th>
                <th>Note moy.</th>
                <th>Mise à jour</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((c) => (
                <tr key={c.id}>
                  <td>
                    <strong>{c.title || c.session_id.slice(0, 12)}</strong>
                    <div className="kpi-sub">{c.session_id}</div>
                  </td>
                  <td>{c.language}</td>
                  <td>
                    <span className={`badge badge-${c.status}`}>{c.status}</span>
                  </td>
                  <td>{c.message_count}</td>
                  <td>{c.avg_rating != null ? `${c.avg_rating}/5` : "—"}</td>
                  <td>{formatDate(c.updated_at)}</td>
                  <td className="toolbar">
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => openDetail(c.session_id)}
                    >
                      Voir
                    </button>
                    {isAdmin && (
                      <button
                        className="btn btn-danger btn-sm"
                        onClick={() => handleDelete(c.session_id)}
                      >
                        Supprimer
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {!data.items.length && (
                <tr>
                  <td colSpan={7}>Aucune conversation trouvée.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="pagination">
          <button
            className="btn btn-secondary btn-sm"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - limit))}
          >
            Précédent
          </button>
          <span>
            {data.total ? offset + 1 : 0}–{Math.min(offset + limit, data.total)} / {data.total}
          </span>
          <button
            className="btn btn-secondary btn-sm"
            disabled={offset + limit >= data.total}
            onClick={() => setOffset(offset + limit)}
          >
            Suivant
          </button>
        </div>
      </div>

      {detail && (
        <div className="panel">
          <div className="panel-header">
            <h2>Historique : {detail.conversation.session_id}</h2>
            <button className="btn btn-secondary btn-sm" onClick={() => setDetail(null)}>
              Fermer
            </button>
          </div>
          <div className="thread">
            {detail.messages.map((m) => (
              <div className={`msg msg-${m.sender}`} key={m.id}>
                <div>{m.content}</div>
                <div className="msg-meta">
                  {m.sender} · {formatDate(m.created_at)}
                  {m.response_time_ms != null ? ` · ${m.response_time_ms} ms` : ""}
                  {m.status && m.sender === "assistant" ? ` · ${m.status}` : ""}
                </div>
              </div>
            ))}
          </div>
          {detail.feedbacks?.length > 0 && (
            <div className="alert-info">
              <strong>Feedbacks :</strong>{" "}
              {detail.feedbacks
                .map((f) => `${f.rating}/5 ${f.comment ? `("${f.comment}")` : ""}`)
                .join(" · ")}
            </div>
          )}
        </div>
      )}
    </>
  );
}

function UsersTab({ isAdmin, onAuthError }) {
  const [data, setData] = useState({ items: [], total: 0 });
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const params = { limit: 50 };
      if (search.trim()) params.search = search.trim();
      setData(await fetchUsers(params));
    } catch (err) {
      if (err.status === 401) return onAuthError();
      setError(err.message);
    }
  }, [search, onAuthError]);

  useEffect(() => {
    load();
  }, [load]);

  async function toggleActive(user) {
    try {
      await updateUser(user.id, { is_active: !user.is_active });
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Utilisateurs ({data.total})</h2>
        <input
          placeholder="Nom ou email..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      {error && <div className="alert-error">{error}</div>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Utilisateur</th>
              <th>Email</th>
              <th>Rôle</th>
              <th>Statut</th>
              <th>Conversations</th>
              <th>Dernière connexion</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((u) => (
              <tr key={u.id}>
                <td>{u.username}</td>
                <td>{u.email}</td>
                <td>
                  <span className={`badge badge-${u.role}`}>{u.role}</span>
                </td>
                <td>
                  <span className={`badge ${u.is_active ? "badge-active" : "badge-inactive"}`}>
                    {u.is_active ? "actif" : "inactif"}
                  </span>
                </td>
                <td>{u.conversation_count ?? 0}</td>
                <td>{formatDate(u.last_login_at)}</td>
                <td>
                  {isAdmin && (
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => toggleActive(u)}
                    >
                      {u.is_active ? "Désactiver" : "Activer"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function FeedbacksTab({ onAuthError }) {
  const [data, setData] = useState({ items: [], total: 0 });
  const [rating, setRating] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const params = { limit: 50 };
    if (rating) params.rating = rating;
    fetchFeedbacks(params)
      .then(setData)
      .catch((err) => {
        if (err.status === 401) return onAuthError();
        setError(err.message);
      });
  }, [rating, onAuthError]);

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Feedbacks ({data.total})</h2>
        <select value={rating} onChange={(e) => setRating(e.target.value)}>
          <option value="">Toutes notes</option>
          {[5, 4, 3, 2, 1].map((n) => (
            <option key={n} value={n}>
              {n} / 5
            </option>
          ))}
        </select>
      </div>
      {error && <div className="alert-error">{error}</div>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Session</th>
              <th>Note</th>
              <th>Sentiment</th>
              <th>Commentaire</th>
              <th>Date</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((f) => (
              <tr key={f.id}>
                <td>{f.session_id}</td>
                <td>{f.rating}/5</td>
                <td>
                  <span className={`badge badge-${f.sentiment || "neutral"}`}>
                    {f.sentiment || "neutral"}
                  </span>
                </td>
                <td>{f.comment || "—"}</td>
                <td>{formatDate(f.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function FaqTab({ isAdmin, onAuthError }) {
  const [data, setData] = useState({ items: [], total: 0 });
  const [form, setForm] = useState({
    question: "",
    answer: "",
    language: "fr",
    category: "general",
    source: "",
    validated: true,
  });
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      setData(await fetchFaqList({ limit: 100 }));
    } catch (err) {
      if (err.status === 401) return onAuthError();
      setError(err.message);
    }
  }, [onAuthError]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e) {
    e.preventDefault();
    setError("");
    try {
      await createFaq(form);
      setForm({
        question: "",
        answer: "",
        language: "fr",
        category: "general",
        source: "",
        validated: true,
      });
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function toggleValidated(item) {
    try {
      await updateFaq(item.id, { validated: !item.validated });
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(id) {
    if (!confirm("Supprimer cette entrée FAQ ?")) return;
    try {
      await deleteFaq(id);
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      {isAdmin && (
        <form className="panel" onSubmit={handleCreate}>
          <div className="panel-header">
            <h2>Ajouter une entrée FAQ</h2>
          </div>
          {error && <div className="alert-error">{error}</div>}
          <div className="faq-grid">
            <div className="form-field">
              <label>Catégorie</label>
              <input
                value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
                required
              />
            </div>
            <div className="form-field">
              <label>Langue</label>
              <select
                value={form.language}
                onChange={(e) => setForm({ ...form, language: e.target.value })}
              >
                <option value="fr">Français</option>
                <option value="ar">Arabe</option>
                <option value="darija">Darija</option>
              </select>
            </div>
            <div className="form-field">
              <label>Source officielle</label>
              <input
                value={form.source}
                onChange={(e) => setForm({ ...form, source: e.target.value })}
              />
            </div>
          </div>
          <div className="form-field">
            <label>Question</label>
            <input
              value={form.question}
              onChange={(e) => setForm({ ...form, question: e.target.value })}
              required
            />
          </div>
          <div className="form-field">
            <label>Réponse</label>
            <textarea
              rows={3}
              value={form.answer}
              onChange={(e) => setForm({ ...form, answer: e.target.value })}
              required
            />
          </div>
          <button className="btn" type="submit">
            Enregistrer
          </button>
        </form>
      )}
      <div className="panel">
        <div className="panel-header">
          <h2>Entrées FAQ ({data.total})</h2>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Question</th>
                <th>Catégorie</th>
                <th>Langue</th>
                <th>Statut</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <strong>{item.question}</strong>
                    <div className="kpi-sub">{item.answer}</div>
                  </td>
                  <td>{item.category}</td>
                  <td>{item.language}</td>
                  <td>
                    <span
                      className={`badge ${item.validated ? "badge-active" : "badge-neutral"}`}
                    >
                      {item.validated ? "validée" : "brouillon"}
                    </span>
                  </td>
                  <td className="toolbar">
                    {isAdmin && (
                      <>
                        <button
                          className="btn btn-secondary btn-sm"
                          onClick={() => toggleValidated(item)}
                        >
                          {item.validated ? "Invalider" : "Valider"}
                        </button>
                        <button
                          className="btn btn-danger btn-sm"
                          onClick={() => handleDelete(item.id)}
                        >
                          Supprimer
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
              {!data.items.length && (
                <tr>
                  <td colSpan={5}>Aucune entrée FAQ pour le moment.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

function AuditTab({ onAuthError }) {
  const [data, setData] = useState({ items: [], total: 0 });
  const [error, setError] = useState("");

  useEffect(() => {
    fetchAuditLogs({ limit: 50 })
      .then(setData)
      .catch((err) => {
        if (err.status === 401) return onAuthError();
        setError(err.message);
      });
  }, [onAuthError]);

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Journal d'audit ({data.total})</h2>
      </div>
      {error && <div className="alert-error">{error}</div>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Acteur</th>
              <th>Action</th>
              <th>Ressource</th>
              <th>IP</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((log) => (
              <tr key={log.id}>
                <td>{formatDate(log.created_at)}</td>
                <td>{log.actor_username || log.actor_user_id || "—"}</td>
                <td>{log.action}</td>
                <td>
                  {log.resource_type} {log.resource_id ? `#${log.resource_id}` : ""}
                </td>
                <td>{log.ip_address || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function AdminApp() {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(true);
  const [tab, setTab] = useState("dashboard");
  const [stats, setStats] = useState(null);

  const handleLogout = useCallback(() => {
    setToken("");
    setUser(null);
    setStats(null);
  }, []);

  useEffect(() => {
    if (!getToken()) {
      setChecking(false);
      return;
    }
    fetchMe()
      .then((profile) => {
        if (["admin", "supervisor"].includes(profile.role)) {
          setUser(profile);
        } else {
          handleLogout();
        }
      })
      .catch(handleLogout)
      .finally(() => setChecking(false));
  }, [handleLogout]);

  useEffect(() => {
    if (user && tab === "dashboard") {
      fetchStats()
        .then(setStats)
        .catch((err) => {
          if (err.status === 401) handleLogout();
        });
    }
  }, [user, tab, handleLogout]);

  if (checking) {
    return <div className="login-shell">Vérification de la session...</div>;
  }

  if (!user) {
    return <LoginScreen onAuthenticated={setUser} />;
  }

  const isAdmin = user.role === "admin";

  return (
    <div className="admin-layout">
      <header className="topbar">
        <div className="topbar-brand">
          <strong>NARSA AI Assistant — Back-office</strong>
          <span>Supervision, historique, utilisateurs, FAQ et statistiques</span>
        </div>
        <div className="topbar-user">
          <span>
            {user.username} ({user.role})
          </span>
          <button className="btn btn-secondary btn-sm" onClick={handleLogout}>
            Déconnexion
          </button>
        </div>
      </header>
      <nav className="nav-tabs">
        {TABS.map((item) => (
          <button
            key={item.id}
            className={`nav-tab ${tab === item.id ? "active" : ""}`}
            onClick={() => setTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>
      <main className="content">
        {tab === "dashboard" && <DashboardTab stats={stats} />}
        {tab === "conversations" && (
          <ConversationsTab isAdmin={isAdmin} onAuthError={handleLogout} />
        )}
        {tab === "users" && <UsersTab isAdmin={isAdmin} onAuthError={handleLogout} />}
        {tab === "feedbacks" && <FeedbacksTab onAuthError={handleLogout} />}
        {tab === "faq" && <FaqTab isAdmin={isAdmin} onAuthError={handleLogout} />}
        {tab === "audit" && <AuditTab onAuthError={handleLogout} />}
      </main>
    </div>
  );
}
