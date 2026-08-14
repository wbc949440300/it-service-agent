import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { CheckSquare2, ClipboardList, FilePlus2, LogOut, RefreshCw, Search, Send, ShieldCheck } from "lucide-react";
import { api, storeToken, storedToken } from "./api";
import { AuthScreen } from "./components/AuthScreen";
import { Status, TicketDrawer } from "./components/TicketDrawer";
import type { Ticket, User, WorkflowRun } from "./types";
import "./styles.css";

type View = "tickets" | "new" | "approvals";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<View>("tickets");
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [approvals, setApprovals] = useState<WorkflowRun[]>([]);
  const [selected, setSelected] = useState<Ticket | null>(null);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState("");
  const canApprove = user?.role === "approver" || user?.role === "admin";

  const loadData = useCallback(async (currentUser: User) => {
    setLoading(true);
    try {
      const [ticketPage, approvalPage] = await Promise.all([
        api.tickets(),
        currentUser.role === "approver" || currentUser.role === "admin" ? api.approvals() : Promise.resolve({ items: [] }),
      ]);
      setTickets(ticketPage.items);
      setApprovals(approvalPage.items);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "数据加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!storedToken()) { setLoading(false); return; }
    api.me().then((identity) => { setUser(identity); return loadData(identity); }).catch(() => { storeToken(null); setLoading(false); });
  }, [loadData]);

  const visibleTickets = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return needle ? tickets.filter((ticket) => `${ticket.id} ${ticket.title} ${ticket.requester}`.toLowerCase().includes(needle)) : tickets;
  }, [tickets, query]);

  if (!user) return loading ? <div className="boot-screen">正在载入工作台</div> : <AuthScreen onAuthenticated={(identity) => { setUser(identity); loadData(identity); }} />;

  async function selectTicket(id: string) {
    try { setSelected(await api.ticket(id)); } catch (error) { setNotice(error instanceof Error ? error.message : "无法打开工单"); }
  }

  function logout() { storeToken(null); setUser(null); setTickets([]); setApprovals([]); }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand"><span>IT</span><strong>Service Desk</strong></div>
        <nav>
          <NavButton active={view === "tickets"} onClick={() => setView("tickets")} icon={<ClipboardList size={18} />} label="工单" count={tickets.length} />
          <NavButton active={view === "new"} onClick={() => setView("new")} icon={<FilePlus2 size={18} />} label="提交工单" />
          {canApprove ? <NavButton active={view === "approvals"} onClick={() => setView("approvals")} icon={<ShieldCheck size={18} />} label="审批" count={approvals.length} /> : null}
        </nav>
        <div className="profile"><div className="avatar">{user.full_name.slice(0, 1)}</div><div><strong>{user.full_name}</strong><span>{roleLabel(user.role)}</span></div><button className="icon-button dark" onClick={logout} aria-label="退出登录"><LogOut size={17} /></button></div>
      </aside>
      <main className="workspace">
        <header className="topbar"><div><h1>{view === "tickets" ? "工单" : view === "new" ? "提交工单" : "审批工作台"}</h1><p>{user.department ?? user.email}</p></div><button className="icon-button" aria-label="刷新" onClick={() => loadData(user)}><RefreshCw size={17} /></button></header>
        {notice ? <div className="notice" role="status">{notice}<button onClick={() => setNotice("")}>关闭</button></div> : null}
        {view === "tickets" ? <TicketsView tickets={visibleTickets} query={query} setQuery={setQuery} loading={loading} onSelect={selectTicket} /> : null}
        {view === "new" ? <NewTicketView user={user} onCreated={async (message) => { setNotice(message); setView("tickets"); await loadData(user); }} /> : null}
        {view === "approvals" && canApprove ? <ApprovalsView approvals={approvals} onCompleted={async (message) => { setNotice(message); await loadData(user); }} /> : null}
      </main>
      <TicketDrawer ticket={selected} onClose={() => setSelected(null)} />
    </div>
  );
}

function NavButton({ active, onClick, icon, label, count }: { active: boolean; onClick: () => void; icon: React.ReactNode; label: string; count?: number }) {
  return <button className={active ? "active" : ""} onClick={onClick}>{icon}<span>{label}</span>{count !== undefined ? <b>{count}</b> : null}</button>;
}

function TicketsView({ tickets, query, setQuery, loading, onSelect }: { tickets: Ticket[]; query: string; setQuery: (value: string) => void; loading: boolean; onSelect: (id: string) => void }) {
  return <section className="content-section"><div className="section-toolbar"><div className="search"><Search size={16} /><input aria-label="搜索工单" placeholder="搜索编号、标题或申请人" value={query} onChange={(e) => setQuery(e.target.value)} /></div><span>{tickets.length} 条记录</span></div><div className="table-wrap"><table><thead><tr><th>工单</th><th>优先级</th><th>状态</th><th>支持组</th><th>更新时间</th></tr></thead><tbody>{tickets.map((ticket) => <tr key={ticket.id} tabIndex={0} onClick={() => onSelect(ticket.id)} onKeyDown={(event) => { if (event.key === "Enter") onSelect(ticket.id); }}><td><strong>{ticket.title}</strong><span className="mono">{ticket.id} · {ticket.requester}</span></td><td><span className={`priority priority-${ticket.priority}`}>{ticket.priority}</span></td><td><Status value={ticket.status} /></td><td>{ticket.assigned_team}</td><td>{formatDate(ticket.updated_at)}</td></tr>)}</tbody></table>{!loading && !tickets.length ? <div className="empty-state"><ClipboardList size={26} /><strong>暂无工单</strong></div> : null}{loading ? <div className="loading-row">正在读取工单</div> : null}</div></section>;
}

function NewTicketView({ user, onCreated }: { user: User; onCreated: (message: string) => Promise<void> }) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); const data = new FormData(event.currentTarget); setBusy(true); setError(""); try { const result = await api.submitTicket({ title: String(data.get("title")), description: String(data.get("description")), department: String(data.get("department") || "") || undefined }); await onCreated(result.status === "waiting_approval" ? "工单已创建并进入审批队列" : "工单已创建"); } catch (caught) { setError(caught instanceof Error ? caught.message : "提交失败"); } finally { setBusy(false); } }
  return <section className="form-surface"><form onSubmit={submit}><div className="form-heading"><FilePlus2 size={22} /><div><h2>描述需要处理的问题</h2><p>申请人身份将使用当前登录账号。</p></div></div><label>标题<input name="title" required maxLength={200} placeholder="简要描述问题" /></label><label>详细描述<textarea name="description" required rows={8} placeholder="说明影响范围、错误信息和已经尝试的操作" /></label><label>部门<input name="department" defaultValue={user.department ?? ""} maxLength={100} /></label>{error ? <p className="form-error">{error}</p> : null}<div className="form-actions"><button className="primary-button" disabled={busy}>{busy ? "Agent 正在分析" : "提交工单"}<Send size={16} /></button></div></form></section>;
}

function ApprovalsView({ approvals, onCompleted }: { approvals: WorkflowRun[]; onCompleted: (message: string) => Promise<void> }) {
  const [busy, setBusy] = useState("");
  async function decide(run: WorkflowRun, decision: "approve" | "reject", comment: string) { setBusy(run.thread_id); try { await api.resume(run.thread_id, { run_id: run.run_id, decision, comment }); await onCompleted(decision === "approve" ? "审批已通过" : "审批已拒绝"); } finally { setBusy(""); } }
  return <section className="approval-list">{approvals.map((run) => <ApprovalRow key={run.thread_id} run={run} busy={busy === run.thread_id} onDecide={decide} />)}{!approvals.length ? <div className="empty-state large"><CheckSquare2 size={30} /><strong>审批队列已清空</strong></div> : null}</section>;
}

function ApprovalRow({ run, busy, onDecide }: { run: WorkflowRun; busy: boolean; onDecide: (run: WorkflowRun, decision: "approve" | "reject", comment: string) => Promise<void> }) {
  const [comment, setComment] = useState(""); const [error, setError] = useState(""); const reasons = run.interrupt?.reasons ?? [];
  async function submit(decision: "approve" | "reject") { setError(""); try { await onDecide(run, decision, comment); } catch (caught) { setError(caught instanceof Error ? caught.message : "审批提交失败"); } }
  return <article className="approval-row"><div className="risk-rail" /><div className="approval-main"><div className="approval-title"><div><span className="mono">{run.ticket_id}</span><h2>高风险操作审批</h2></div><span className="risk-label">{run.interrupt?.risk_level ?? "high"}</span></div><ul>{reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul><textarea aria-label="审批意见" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="填写审批意见" rows={3} />{error ? <p className="form-error">{error}</p> : null}<div className="approval-actions"><button className="secondary-button danger" disabled={busy || !comment.trim()} onClick={() => submit("reject")}>拒绝</button><button className="primary-button" disabled={busy || !comment.trim()} onClick={() => submit("approve")}>{busy ? "处理中" : "批准"}</button></div></div></article>;
}

function roleLabel(role: User["role"]) { return { requester: "申请人", support_agent: "支持工程师", approver: "审批人", admin: "管理员" }[role]; }
function formatDate(value: string) { return new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(new Date(value)); }
