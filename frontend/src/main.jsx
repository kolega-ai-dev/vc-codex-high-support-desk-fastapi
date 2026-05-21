import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  AlertTriangle,
  Archive,
  Bell,
  BookOpen,
  CheckCircle2,
  Download,
  FileText,
  Filter,
  KeyRound,
  LogOut,
  MessageSquare,
  Plus,
  Search,
  Send,
  Shield,
  Upload,
  UserCog,
  Users
} from "lucide-react";
import "./styles.css";

const jsonHeaders = { "Content-Type": "application/json" };
const API_BASE = import.meta.env.VITE_API_BASE || "";

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    ...options,
    headers: options.body instanceof FormData ? options.headers || {} : { ...jsonHeaders, ...(options.headers || {}) }
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const payload = await response.json();
      detail = payload.detail || detail;
    } catch {
      detail = await response.text();
    }
    throw new Error(detail);
  }
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) return response.json();
  return response.text();
}

function Field({ label, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}

function StatusPill({ value }) {
  return <span className={`pill ${String(value).replaceAll("_", "-")}`}>{value}</span>;
}

function Priority({ value }) {
  return <span className={`priority ${value}`}>{value}</span>;
}

function EmptyState({ icon: Icon = FileText, title, body }) {
  return (
    <div className="empty">
      <Icon size={28} />
      <strong>{title}</strong>
      <span>{body}</span>
    </div>
  );
}

function LoginScreen({ onLogin }) {
  const [mode, setMode] = useState("login");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    email: "admin@supportdesk.local",
    password: "DemoPass!2026",
    organization_name: "",
    organization_domain: "",
    full_name: "",
    reset_token: "",
    new_password: ""
  });

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      if (mode === "login") {
        const user = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ email: form.email, password: form.password }) });
        onLogin(user);
      } else if (mode === "register") {
        const user = await api("/api/auth/register", { method: "POST", body: JSON.stringify(form) });
        onLogin(user);
      } else {
        if (form.reset_token.trim()) {
          await api("/api/auth/password-reset/confirm", {
            method: "POST",
            body: JSON.stringify({ token: form.reset_token, password: form.new_password })
          });
          setMessage("Password reset complete. Sign in with the new password.");
        } else {
          await api("/api/auth/password-reset/request", { method: "POST", body: JSON.stringify({ email: form.email }) });
          setMessage("Reset token written to the local email outbox.");
        }
      }
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <main className="entry">
      <section className="entry-panel">
        <div className="brand-row">
          <Shield size={28} />
          <div>
            <h1>Customer Support Desk</h1>
            <p>Secure ticket operations for SaaS support teams.</p>
          </div>
        </div>
        <div className="segmented">
          {["login", "register", "reset"].map((item) => (
            <button key={item} className={mode === item ? "active" : ""} onClick={() => setMode(item)} type="button">
              {item}
            </button>
          ))}
        </div>
        <form className="stack" onSubmit={submit}>
          {mode === "register" && (
            <>
              <Field label="Organization name">
                <input value={form.organization_name} onChange={(e) => setForm({ ...form, organization_name: e.target.value })} required />
              </Field>
              <Field label="Organization domain">
                <input value={form.organization_domain} onChange={(e) => setForm({ ...form, organization_domain: e.target.value })} required />
              </Field>
              <Field label="Full name">
                <input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required />
              </Field>
            </>
          )}
          <Field label="Email">
            <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
          </Field>
          {mode !== "reset" && (
            <Field label="Password">
              <input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
            </Field>
          )}
          {mode === "reset" && (
            <>
              <Field label="Reset token">
                <input value={form.reset_token} onChange={(e) => setForm({ ...form, reset_token: e.target.value })} />
              </Field>
              <Field label="New password">
                <input type="password" value={form.new_password} onChange={(e) => setForm({ ...form, new_password: e.target.value })} />
              </Field>
            </>
          )}
          {error && <div className="notice error">{error}</div>}
          {message && <div className="notice success">{message}</div>}
          <button className="primary" type="submit">
            <Shield size={16} />
            {mode === "login" ? "Sign in" : mode === "register" ? "Create account" : form.reset_token ? "Confirm reset" : "Request reset"}
          </button>
        </form>
        <div className="demo-grid">
          <span>admin@supportdesk.local</span>
          <span>agent@supportdesk.local</span>
          <span>lead1@supportdesk.local</span>
          <span>customer@client1.example</span>
        </div>
      </section>
    </main>
  );
}

function App() {
  const [user, setUser] = useState(null);
  const [meta, setMeta] = useState(null);
  const [view, setView] = useState("dashboard");
  const [selectedTicketId, setSelectedTicketId] = useState(null);
  const [error, setError] = useState("");

  const loadSession = async () => {
    try {
      const me = await api("/api/auth/me");
      setUser(me);
    } catch {
      setUser(null);
    }
  };

  useEffect(() => {
    loadSession();
  }, []);

  useEffect(() => {
    if (!user) return;
    api("/api/metadata").then(setMeta).catch((err) => setError(err.message));
  }, [user]);

  const logout = async () => {
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    setUser(null);
    setView("dashboard");
  };

  const openTicket = (id) => {
    setSelectedTicketId(id);
    setView("ticket-detail");
  };

  if (!user) return <LoginScreen onLogin={setUser} />;

  const navItems = [
    ["dashboard", "Dashboard", Bell],
    ["tickets", user.role === "customer_user" ? "My Tickets" : "Agent Queue", FileText],
    ["kb", "Knowledge Base", BookOpen],
    ["reports", "Reports", Download]
  ];
  if (user.role !== "customer_user") navItems.splice(2, 0, ["escalations", "Escalations", AlertTriangle]);
  if (user.role === "support_admin") navItems.push(["admin", "Admin", UserCog]);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="logo">
          <Shield />
          <div>
            <strong>Support Desk</strong>
            <span>{user.role.replace("_", " ")}</span>
          </div>
        </div>
        <nav>
          {navItems.map(([id, label, Icon]) => (
            <button key={id} className={view === id ? "active" : ""} onClick={() => setView(id)}>
              <Icon size={18} />
              {label}
            </button>
          ))}
        </nav>
        <button className="ghost logout" onClick={logout}>
          <LogOut size={17} />
          Logout
        </button>
      </aside>
      <section className="workspace">
        <header className="topbar">
          <div>
            <h2>{navItems.find(([id]) => id === view)?.[1] || "Ticket"}</h2>
            <p>{user.full_name} · {user.email}</p>
          </div>
          {error && <div className="notice error compact">{error}</div>}
        </header>
        {view === "dashboard" && <Dashboard user={user} setView={setView} />}
        {view === "tickets" && <TicketList user={user} meta={meta} openTicket={openTicket} setView={setView} />}
        {view === "new-ticket" && <NewTicket meta={meta} onCreated={openTicket} />}
        {view === "ticket-detail" && selectedTicketId && <TicketDetail user={user} ticketId={selectedTicketId} meta={meta} />}
        {view === "escalations" && <Escalations openTicket={openTicket} />}
        {view === "kb" && <KnowledgeBase user={user} />}
        {view === "reports" && <Reports user={user} />}
        {view === "admin" && user.role === "support_admin" && <Admin meta={meta} />}
      </section>
    </div>
  );
}

function Dashboard({ user, setView }) {
  const [data, setData] = useState(null);
  const [notifications, setNotifications] = useState([]);

  useEffect(() => {
    api("/api/dashboard").then(setData);
    api("/api/notifications").then(setNotifications);
  }, []);

  if (!data) return <EmptyState title="Loading dashboard" body="Gathering current support activity." />;
  const counts = data.ticket_counts || {};
  return (
    <div className="grid-layout">
      <section className="panel wide">
        <div className="panel-title">
          <h3>{user.role === "customer_user" ? "Customer Portal" : user.role === "team_lead" ? "Lead Dashboard" : user.role === "support_agent" ? "Agent Dashboard" : "Admin Dashboard"}</h3>
          <button className="primary" onClick={() => setView(user.role === "customer_user" ? "new-ticket" : "tickets")}>
            <Plus size={16} />
            {user.role === "customer_user" ? "New Ticket" : "Open Queue"}
          </button>
        </div>
        <div className="metric-row">
          {Object.entries(counts).map(([status, count]) => (
            <button className="metric" key={status} onClick={() => setView("tickets")}>
              <span>{status}</span>
              <strong>{count}</strong>
            </button>
          ))}
        </div>
      </section>
      <section className="panel">
        <h3>SLA Focus</h3>
        <div className="big-number">{data.overdue}</div>
        <p>Open tickets past resolution target.</p>
      </section>
      <section className="panel">
        <h3>Escalations</h3>
        <div className="big-number">{data.active_escalations}</div>
        <p>Active escalation reviews.</p>
      </section>
      <section className="panel wide">
        <h3>Notifications</h3>
        {notifications.length === 0 ? (
          <EmptyState icon={Bell} title="No notifications" body="Workflow alerts will appear here." />
        ) : (
          <div className="list">
            {notifications.slice(0, 8).map((item) => (
              <div className="list-row" key={item.id}>
                <Bell size={16} />
                <div>
                  <strong>{item.title}</strong>
                  <span>{item.body}</span>
                </div>
                {!item.is_read && <StatusPill value="new" />}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function TicketList({ user, meta, openTicket, setView }) {
  const [tickets, setTickets] = useState([]);
  const [filters, setFilters] = useState({ status_filter: "", priority: "", search: "", overdue: false });
  const [error, setError] = useState("");

  const load = async () => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value) params.set(key, value);
    });
    try {
      const payload = await api(`/api/tickets?${params}`);
      setTickets(payload.tickets);
    } catch (err) {
      setError(err.message);
    }
  };

  useEffect(() => {
    load();
  }, []);

  return (
    <section className="panel wide">
      <div className="panel-title">
        <h3>{user.role === "customer_user" ? "Organization Tickets" : "Workflow Queue"}</h3>
        {user.role === "customer_user" && (
          <button className="primary" onClick={() => setView("new-ticket")}>
            <Plus size={16} />
            New Ticket
          </button>
        )}
      </div>
      <div className="filters">
        <Field label="Search">
          <input value={filters.search} onChange={(e) => setFilters({ ...filters, search: e.target.value })} />
        </Field>
        <Field label="Status">
          <select value={filters.status_filter} onChange={(e) => setFilters({ ...filters, status_filter: e.target.value })}>
            <option value="">Any</option>
            {(meta?.ticket_statuses || []).map((status) => <option key={status}>{status}</option>)}
          </select>
        </Field>
        <Field label="Priority">
          <select value={filters.priority} onChange={(e) => setFilters({ ...filters, priority: e.target.value })}>
            <option value="">Any</option>
            {(meta?.priorities || []).map((priority) => <option key={priority}>{priority}</option>)}
          </select>
        </Field>
        <label className="check">
          <input type="checkbox" checked={filters.overdue} onChange={(e) => setFilters({ ...filters, overdue: e.target.checked })} />
          Overdue
        </label>
        <button onClick={load}>
          <Filter size={16} />
          Apply
        </button>
        <a className="button-link" href="/api/tickets/export.csv">
          <Download size={16} />
          CSV
        </a>
      </div>
      {error && <div className="notice error">{error}</div>}
      {tickets.length === 0 ? (
        <EmptyState title="No tickets found" body="Change filters or create a new support request." />
      ) : (
        <div className="table">
          <div className="table-head ticket-row">
            <span>ID</span><span>Subject</span><span>Priority</span><span>Status</span><span>Queue</span><span>Due</span>
          </div>
          {tickets.map((ticket) => (
            <button className="table-row ticket-row" key={ticket.id} onClick={() => openTicket(ticket.id)}>
              <span>#{ticket.id}</span>
              <strong>{ticket.subject}</strong>
              <Priority value={ticket.priority} />
              <StatusPill value={ticket.status} />
              <span>{ticket.queue?.name}</span>
              <span>{new Date(ticket.resolution_due_at).toLocaleString()}</span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function NewTicket({ meta, onCreated }) {
  const [form, setForm] = useState({ subject: "", description: "", priority: "normal", category_id: "" });
  const [file, setFile] = useState(null);
  const [error, setError] = useState("");

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    try {
      const ticket = await api("/api/tickets", {
        method: "POST",
        body: JSON.stringify({ ...form, category_id: Number(form.category_id) })
      });
      if (file) {
        const data = new FormData();
        data.append("file", file);
        data.append("category", "customer_attachment");
        await api(`/api/tickets/${ticket.id}/attachments`, { method: "POST", body: data });
      }
      onCreated(ticket.id);
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <section className="panel narrow">
      <h3>Create Ticket</h3>
      <form className="stack" onSubmit={submit}>
        <Field label="Subject"><input value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} required /></Field>
        <Field label="Category">
          <select value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })} required>
            <option value="">Select category</option>
            {(meta?.categories || []).map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
          </select>
        </Field>
        <Field label="Priority">
          <select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
            {(meta?.priorities || []).map((priority) => <option key={priority}>{priority}</option>)}
          </select>
        </Field>
        <Field label="Description"><textarea rows="7" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} required /></Field>
        <Field label="Attachment"><input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} /></Field>
        {error && <div className="notice error">{error}</div>}
        <button className="primary" type="submit"><Send size={16} />Submit</button>
      </form>
    </section>
  );
}

function TicketDetail({ user, ticketId, meta }) {
  const [ticket, setTicket] = useState(null);
  const [reply, setReply] = useState("");
  const [note, setNote] = useState("");
  const [escalation, setEscalation] = useState("");
  const [upload, setUpload] = useState({ file: null, category: "customer_attachment" });
  const [error, setError] = useState("");

  const load = () => api(`/api/tickets/${ticketId}`).then(setTicket).catch((err) => setError(err.message));
  useEffect(load, [ticketId]);

  const mutate = async (path, options) => {
    setError("");
    try {
      await api(path, options);
      setReply("");
      setNote("");
      setEscalation("");
      setUpload({ file: null, category: "customer_attachment" });
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  if (!ticket) return <EmptyState title="Loading ticket" body="Fetching ticket detail and history." />;
  const staff = user.role !== "customer_user";

  return (
    <div className="detail-layout">
      <section className="panel wide">
        <div className="panel-title">
          <div>
            <h3>#{ticket.id} {ticket.subject}</h3>
            <p>{ticket.organization.name} · {ticket.category.name}</p>
          </div>
          <div className="actions">
            <Priority value={ticket.priority} />
            <StatusPill value={ticket.status} />
          </div>
        </div>
        {error && <div className="notice error">{error}</div>}
        <p className="description">{ticket.description}</p>
        <div className="sla-strip">
          <span>First response: {new Date(ticket.first_response_due_at).toLocaleString()}</span>
          <span>Resolution: {new Date(ticket.resolution_due_at).toLocaleString()}</span>
          <span>Assigned: {ticket.assigned_agent?.full_name || "Unassigned"}</span>
        </div>
        <div className="actions wrap">
          {staff && <button onClick={() => mutate(`/api/tickets/${ticket.id}/claim`, { method: "POST" })}><CheckCircle2 size={16} />Claim</button>}
          {["open", "pending_customer", "pending_internal", "resolved", "closed"].map((status) => (
            <button key={status} onClick={() => mutate(`/api/tickets/${ticket.id}`, { method: "PATCH", body: JSON.stringify({ status }) })}>{status}</button>
          ))}
        </div>
      </section>
      <section className="panel">
        <h3>Files</h3>
        <div className="list">
          {ticket.attachments.length === 0 ? <EmptyState icon={Archive} title="No files" body="Upload supporting documents." /> : ticket.attachments.map((item) => (
            <a className="list-row" key={item.id} href={`/api/tickets/attachments/${item.id}/download`}>
              <Download size={16} />
              <div><strong>{item.original_filename}</strong><span>{item.category}</span></div>
            </a>
          ))}
        </div>
        <form className="stack compact-stack" onSubmit={(e) => {
          e.preventDefault();
          if (!upload.file) return;
          const data = new FormData();
          data.append("file", upload.file);
          data.append("category", upload.category);
          mutate(`/api/tickets/${ticket.id}/attachments`, { method: "POST", body: data });
        }}>
          {staff && (
            <select value={upload.category} onChange={(e) => setUpload({ ...upload, category: e.target.value })}>
              <option value="customer_attachment">customer_attachment</option>
              <option value="support_evidence">support_evidence</option>
            </select>
          )}
          <input type="file" onChange={(e) => setUpload({ ...upload, file: e.target.files?.[0] || null })} />
          <button type="submit"><Upload size={16} />Upload</button>
        </form>
      </section>
      <section className="panel wide">
        <h3>Conversation</h3>
        <div className="timeline">
          {ticket.replies.map((item) => (
            <div className="event" key={`r-${item.id}`}>
              <MessageSquare size={16} />
              <div><strong>{item.author.full_name}</strong><p>{item.body}</p><span>{new Date(item.created_at).toLocaleString()}</span></div>
            </div>
          ))}
          {staff && ticket.internal_notes.map((item) => (
            <div className="event internal" key={`n-${item.id}`}>
              <Shield size={16} />
              <div><strong>{item.author.full_name} · internal</strong><p>{item.body}</p><span>{new Date(item.created_at).toLocaleString()}</span></div>
            </div>
          ))}
        </div>
        <form className="composer" onSubmit={(e) => {
          e.preventDefault();
          if (reply.trim()) mutate(`/api/tickets/${ticket.id}/replies`, { method: "POST", body: JSON.stringify({ body: reply }) });
        }}>
          <textarea rows="3" value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Write a public reply" />
          <button className="primary" type="submit"><Send size={16} />Reply</button>
        </form>
        {staff && (
          <form className="composer" onSubmit={(e) => {
            e.preventDefault();
            if (note.trim()) mutate(`/api/tickets/${ticket.id}/internal-notes`, { method: "POST", body: JSON.stringify({ body: note }) });
          }}>
            <textarea rows="3" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add staff-only internal note" />
            <button type="submit"><Shield size={16} />Internal Note</button>
          </form>
        )}
      </section>
      {staff && (
        <section className="panel">
          <h3>Escalation</h3>
          <div className="list">
            {ticket.escalations.map((item) => (
              <div className="list-row" key={item.id}>
                <AlertTriangle size={16} />
                <div><strong>{item.status}</strong><span>{item.reason}</span></div>
              </div>
            ))}
          </div>
          <form className="stack compact-stack" onSubmit={(e) => {
            e.preventDefault();
            if (escalation.trim()) mutate(`/api/tickets/${ticket.id}/escalations`, { method: "POST", body: JSON.stringify({ reason: escalation }) });
          }}>
            <textarea rows="4" value={escalation} onChange={(e) => setEscalation(e.target.value)} placeholder="Reason for escalation" />
            <button type="submit"><AlertTriangle size={16} />Escalate</button>
          </form>
        </section>
      )}
    </div>
  );
}

function Escalations({ openTicket }) {
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  const load = () => api("/api/escalations").then(setItems).catch((err) => setError(err.message));
  useEffect(load, []);
  const update = async (id, payload) => {
    try {
      await api(`/api/escalations/${id}`, { method: "PATCH", body: JSON.stringify(payload) });
      load();
    } catch (err) {
      setError(err.message);
    }
  };
  return (
    <section className="panel wide">
      <h3>Escalation Dashboard</h3>
      {error && <div className="notice error">{error}</div>}
      <div className="table">
        <div className="table-head escalation-row"><span>ID</span><span>Ticket</span><span>Status</span><span>Reason</span><span>Actions</span></div>
        {items.map((item) => (
          <div className="table-row escalation-row" key={item.id}>
            <span>#{item.id}</span>
            <button onClick={() => openTicket(item.ticket_id)}>Ticket #{item.ticket_id}</button>
            <StatusPill value={item.status} />
            <span>{item.reason}</span>
            <div className="actions">
              {["accepted", "in_review", "resolved", "rejected"].map((status) => (
                <button key={status} onClick={() => update(item.id, { status, resolution: status === "resolved" ? "Reviewed and resolved." : undefined })}>{status}</button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function KnowledgeBase({ user }) {
  const [articles, setArticles] = useState([]);
  const [query, setQuery] = useState("");
  const [form, setForm] = useState({ title: "", summary: "", body: "", visibility: "public" });
  const [error, setError] = useState("");
  const staff = user.role !== "customer_user";

  const load = () => api(`/api/kb?q=${encodeURIComponent(query)}`).then(setArticles).catch((err) => setError(err.message));
  useEffect(load, []);

  const create = async (event) => {
    event.preventDefault();
    try {
      await api("/api/kb", { method: "POST", body: JSON.stringify(form) });
      setForm({ title: "", summary: "", body: "", visibility: "public" });
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  const transition = async (id, status) => {
    try {
      await api(`/api/kb/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="grid-layout">
      <section className="panel wide">
        <div className="panel-title">
          <h3>Knowledge Base Search</h3>
          <div className="searchbox"><Search size={16} /><input value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.key === "Enter" && load()} /></div>
        </div>
        {error && <div className="notice error">{error}</div>}
        <div className="article-grid">
          {articles.map((article) => (
            <article className="article" key={article.id}>
              <div className="panel-title tight">
                <h4>{article.title}</h4>
                <StatusPill value={article.status} />
              </div>
              <p>{article.summary}</p>
              <small>{article.visibility}</small>
              {staff && (
                <div className="actions wrap">
                  {["in_review", "published", "archived", "draft"].map((status) => (
                    <button key={status} onClick={() => transition(article.id, status)}>{status}</button>
                  ))}
                </div>
              )}
            </article>
          ))}
        </div>
      </section>
      {staff && (
        <section className="panel">
          <h3>Author Article</h3>
          <form className="stack" onSubmit={create}>
            <Field label="Title"><input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required /></Field>
            <Field label="Summary"><textarea rows="3" value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} required /></Field>
            <Field label="Body"><textarea rows="8" value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} required /></Field>
            <Field label="Visibility">
              <select value={form.visibility} onChange={(e) => setForm({ ...form, visibility: e.target.value })}>
                <option value="public">public</option>
                <option value="staff_only">staff_only</option>
              </select>
            </Field>
            <button className="primary" type="submit"><BookOpen size={16} />Save Draft</button>
          </form>
        </section>
      )}
    </div>
  );
}

function Reports({ user }) {
  const [summary, setSummary] = useState(null);
  useEffect(() => {
    api("/api/reports/summary").then(setSummary);
  }, []);
  return (
    <section className="panel wide">
      <h3>SLA and Operational Reports</h3>
      {summary && (
        <div className="metric-row">
          {Object.entries(summary).map(([key, value]) => (
            <div className="metric" key={key}><span>{key}</span><strong>{value}</strong></div>
          ))}
        </div>
      )}
      <div className="export-row">
        {["tickets", "sla", ...(user.role === "customer_user" ? [] : ["escalations"])].map((name) => (
          <a className="button-link primary" key={name} href={`/api/reports/exports/${name}.csv`}>
            <Download size={16} />
            Export {name}
          </a>
        ))}
      </div>
    </section>
  );
}

function Admin({ meta }) {
  const [tab, setTab] = useState("users");
  return (
    <div className="panel wide">
      <div className="segmented admin-tabs">
        {["users", "settings", "imports", "integrations", "audit"].map((item) => (
          <button key={item} className={tab === item ? "active" : ""} onClick={() => setTab(item)}>{item}</button>
        ))}
      </div>
      {tab === "users" && <AdminUsers meta={meta} />}
      {tab === "settings" && <AdminSettings meta={meta} />}
      {tab === "imports" && <AdminImports />}
      {tab === "integrations" && <AdminIntegrations />}
      {tab === "audit" && <AuditLog />}
    </div>
  );
}

function AdminUsers({ meta }) {
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState({ email: "", full_name: "", role: "customer_user", password: "DemoPass!2026", organization_id: "", team_id: "" });
  const [error, setError] = useState("");
  const load = () => api("/api/admin/users").then(setUsers).catch((err) => setError(err.message));
  useEffect(load, []);
  const create = async (event) => {
    event.preventDefault();
    try {
      const payload = { ...form, organization_id: form.organization_id ? Number(form.organization_id) : null, team_id: form.team_id ? Number(form.team_id) : null };
      await api("/api/admin/users", { method: "POST", body: JSON.stringify(payload) });
      load();
    } catch (err) {
      setError(err.message);
    }
  };
  const toggle = async (user) => {
    await api(`/api/admin/users/${user.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !user.is_active }) });
    load();
  };
  return (
    <div className="split">
      <section>
        <h3>Users</h3>
        {error && <div className="notice error">{error}</div>}
        <div className="list tall">
          {users.map((user) => (
            <div className="list-row" key={user.id}>
              <Users size={16} />
              <div><strong>{user.full_name}</strong><span>{user.email} · {user.role}</span></div>
              <button onClick={() => toggle(user)}>{user.is_active ? "Disable" : "Enable"}</button>
            </div>
          ))}
        </div>
      </section>
      <section>
        <h3>Create User</h3>
        <form className="stack" onSubmit={create}>
          <Field label="Email"><input value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required /></Field>
          <Field label="Name"><input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required /></Field>
          <Field label="Role">
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              {["customer_user", "support_agent", "team_lead", "support_admin"].map((role) => <option key={role}>{role}</option>)}
            </select>
          </Field>
          <Field label="Organization ID"><input value={form.organization_id} onChange={(e) => setForm({ ...form, organization_id: e.target.value })} /></Field>
          <Field label="Team">
            <select value={form.team_id} onChange={(e) => setForm({ ...form, team_id: e.target.value })}>
              <option value="">None</option>
              {(meta?.teams || []).map((team) => <option value={team.id} key={team.id}>{team.name}</option>)}
            </select>
          </Field>
          <button className="primary" type="submit"><Plus size={16} />Create</button>
        </form>
      </section>
    </div>
  );
}

function AdminSettings({ meta }) {
  const [teams, setTeams] = useState(meta?.teams || []);
  const [queues, setQueues] = useState(meta?.queues || []);
  const [categories, setCategories] = useState(meta?.categories || []);
  const [slas, setSlas] = useState(meta?.slas || []);
  const [teamForm, setTeamForm] = useState({ name: "", description: "" });
  const [queueForm, setQueueForm] = useState({ name: "", team_id: "", description: "" });
  const [categoryForm, setCategoryForm] = useState({ name: "", description: "" });
  const [slaForm, setSlaForm] = useState({ name: "Standard", priority: "normal", first_response_minutes: 60, resolution_minutes: 480 });
  const [error, setError] = useState("");

  const load = () => {
    api("/api/admin/teams").then(setTeams);
    api("/api/admin/queues").then(setQueues);
    api("/api/admin/categories").then(setCategories);
    api("/api/admin/slas").then(setSlas);
  };

  useEffect(load, []);

  const create = async (path, payload, reset) => {
    setError("");
    try {
      await api(path, { method: "POST", body: JSON.stringify(payload) });
      reset();
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="settings-grid">
      <section>
        <h3>Teams</h3>
        {error && <div className="notice error">{error}</div>}
        {teams.map((item) => <div className="list-row" key={item.id}><Users size={16} /><div><strong>{item.name}</strong><span>{item.description}</span></div></div>)}
        <form className="stack compact-stack" onSubmit={(e) => {
          e.preventDefault();
          create("/api/admin/teams", teamForm, () => setTeamForm({ name: "", description: "" }));
        }}>
          <input placeholder="Team name" value={teamForm.name} onChange={(e) => setTeamForm({ ...teamForm, name: e.target.value })} required />
          <input placeholder="Description" value={teamForm.description} onChange={(e) => setTeamForm({ ...teamForm, description: e.target.value })} />
          <button type="submit"><Plus size={16} />Add team</button>
        </form>
      </section>
      <section>
        <h3>Queues</h3>
        {queues.map((item) => <div className="list-row" key={item.id}><Archive size={16} /><div><strong>{item.name}</strong><span>Team #{item.team_id}</span></div></div>)}
        <form className="stack compact-stack" onSubmit={(e) => {
          e.preventDefault();
          create("/api/admin/queues", { ...queueForm, team_id: Number(queueForm.team_id) }, () => setQueueForm({ name: "", team_id: "", description: "" }));
        }}>
          <input placeholder="Queue name" value={queueForm.name} onChange={(e) => setQueueForm({ ...queueForm, name: e.target.value })} required />
          <select value={queueForm.team_id} onChange={(e) => setQueueForm({ ...queueForm, team_id: e.target.value })} required>
            <option value="">Team</option>
            {teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
          </select>
          <button type="submit"><Plus size={16} />Add queue</button>
        </form>
      </section>
      <section>
        <h3>Categories</h3>
        {categories.map((item) => <div className="list-row" key={item.id}><FileText size={16} /><div><strong>{item.name}</strong><span>{item.description}</span></div></div>)}
        <form className="stack compact-stack" onSubmit={(e) => {
          e.preventDefault();
          create("/api/admin/categories", categoryForm, () => setCategoryForm({ name: "", description: "" }));
        }}>
          <input placeholder="Category name" value={categoryForm.name} onChange={(e) => setCategoryForm({ ...categoryForm, name: e.target.value })} required />
          <input placeholder="Description" value={categoryForm.description} onChange={(e) => setCategoryForm({ ...categoryForm, description: e.target.value })} />
          <button type="submit"><Plus size={16} />Add category</button>
        </form>
      </section>
      <section>
        <h3>SLAs</h3>
        {slas.map((item) => <div className="list-row" key={item.id}><AlertTriangle size={16} /><div><strong>{item.priority}</strong><span>{item.first_response_minutes}m first response · {item.resolution_minutes}m resolution</span></div></div>)}
        <form className="stack compact-stack" onSubmit={(e) => {
          e.preventDefault();
          create("/api/admin/slas", slaForm, () => setSlaForm({ name: "Standard", priority: "normal", first_response_minutes: 60, resolution_minutes: 480 }));
        }}>
          <input placeholder="SLA name" value={slaForm.name} onChange={(e) => setSlaForm({ ...slaForm, name: e.target.value })} required />
          <select value={slaForm.priority} onChange={(e) => setSlaForm({ ...slaForm, priority: e.target.value })}>
            {["low", "normal", "high", "urgent"].map((priority) => <option key={priority}>{priority}</option>)}
          </select>
          <input type="number" min="1" value={slaForm.first_response_minutes} onChange={(e) => setSlaForm({ ...slaForm, first_response_minutes: Number(e.target.value) })} />
          <input type="number" min="1" value={slaForm.resolution_minutes} onChange={(e) => setSlaForm({ ...slaForm, resolution_minutes: Number(e.target.value) })} />
          <button type="submit"><Plus size={16} />Add SLA</button>
        </form>
      </section>
    </div>
  );
}

function AdminImports() {
  const [file, setFile] = useState(null);
  const [result, setResult] = useState("");
  const submit = async (event) => {
    event.preventDefault();
    if (!file) return;
    const data = new FormData();
    data.append("file", file);
    const payload = await api("/api/admin/imports/customers", { method: "POST", body: data });
    setResult(`Created ${payload.created_orgs} organizations and ${payload.created_users} users.`);
  };
  return (
    <section className="narrow">
      <h3>Customer CSV Import</h3>
      <form className="stack" onSubmit={submit}>
        <input type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        <button className="primary" type="submit"><Upload size={16} />Import</button>
      </form>
      {result && <div className="notice success">{result}</div>}
      <div className="export-row">
        {["tickets", "sla", "escalations"].map((name) => (
          <a className="button-link" key={name} href={`/api/admin/exports/${name}.csv`}><Download size={16} />Admin export {name}</a>
        ))}
      </div>
    </section>
  );
}

function AdminIntegrations() {
  const [keys, setKeys] = useState([]);
  const [hooks, setHooks] = useState([]);
  const [newKey, setNewKey] = useState("");
  const [createdKey, setCreatedKey] = useState("");
  const [hook, setHook] = useState({ name: "", url: "local://webhook-outbox", events: ["ticket.created", "ticket.updated"] });
  const load = () => {
    api("/api/admin/api-keys").then(setKeys);
    api("/api/admin/webhooks").then(setHooks);
  };
  useEffect(load, []);
  const createKey = async () => {
    const payload = await api("/api/admin/api-keys", { method: "POST", body: JSON.stringify({ name: newKey || "UI key" }) });
    setCreatedKey(payload.key);
    load();
  };
  const createHook = async (event) => {
    event.preventDefault();
    await api("/api/admin/webhooks", { method: "POST", body: JSON.stringify(hook) });
    load();
  };
  return (
    <div className="split">
      <section>
        <h3>API Keys</h3>
        <div className="composer inline"><input value={newKey} onChange={(e) => setNewKey(e.target.value)} placeholder="Key name" /><button onClick={createKey}><KeyRound size={16} />Create</button></div>
        {createdKey && <div className="notice success">New key: {createdKey}</div>}
        <div className="list">{keys.map((item) => <div className="list-row" key={item.id}><KeyRound size={16} /><div><strong>{item.name}</strong><span>{item.is_active ? "active" : "revoked"}</span></div></div>)}</div>
      </section>
      <section>
        <h3>Webhooks</h3>
        <form className="stack" onSubmit={createHook}>
          <Field label="Name"><input value={hook.name} onChange={(e) => setHook({ ...hook, name: e.target.value })} required /></Field>
          <Field label="URL"><input value={hook.url} onChange={(e) => setHook({ ...hook, url: e.target.value })} required /></Field>
          <button className="primary" type="submit"><Plus size={16} />Add webhook</button>
        </form>
        <div className="list">{hooks.map((item) => <div className="list-row" key={item.id}><Send size={16} /><div><strong>{item.name}</strong><span>{item.url}</span></div></div>)}</div>
      </section>
    </div>
  );
}

function AuditLog() {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    api("/api/admin/audit").then(setRows);
  }, []);
  return (
    <section>
      <h3>Audit Log</h3>
      <div className="table">
        <div className="table-head audit-row"><span>Action</span><span>Entity</span><span>Actor</span><span>Time</span></div>
        {rows.map((row) => (
          <div className="table-row audit-row" key={row.id}>
            <span>{row.action}</span>
            <span>{row.entity_type} #{row.entity_id}</span>
            <span>{row.actor_id || "system"}</span>
            <span>{new Date(row.created_at).toLocaleString()}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

createRoot(document.getElementById("root")).render(<App />);
