import { BookOpenText, CheckCircle2, X } from "lucide-react";
import type { Ticket } from "../types";

export function TicketDrawer({ ticket, onClose }: { ticket: Ticket | null; onClose: () => void }) {
  if (!ticket) return null;
  const citations = ticket.knowledge?.citations ?? [];
  return (
    <div className="drawer-backdrop" onMouseDown={onClose}>
      <aside className="detail-drawer" aria-label="工单详情" onMouseDown={(event) => event.stopPropagation()}>
        <header>
          <div><span className="mono">{ticket.id}</span><h2>{ticket.title}</h2></div>
          <button className="icon-button" onClick={onClose} aria-label="关闭详情"><X size={18} /></button>
        </header>
        <dl className="detail-grid">
          <div><dt>状态</dt><dd><Status value={ticket.status} /></dd></div>
          <div><dt>优先级</dt><dd>{ticket.priority}</dd></div>
          <div><dt>支持组</dt><dd>{ticket.assigned_team}</dd></div>
          <div><dt>申请人</dt><dd>{ticket.requester}</dd></div>
        </dl>
        <section><h3>问题描述</h3><p>{ticket.description}</p></section>
        <section><h3>Agent 摘要</h3><p>{ticket.summary}</p></section>
        <section>
          <h3><BookOpenText size={17} />知识库依据</h3>
          {citations.length ? citations.map((citation) => (
            <article className="citation" key={`${citation.source}-${citation.section}`}>
              <strong>{citation.title}</strong><span>{citation.section} · {citation.source}</span><p>{citation.quote}</p>
            </article>
          )) : <p className="muted">暂无可靠知识库引用。</p>}
        </section>
        {ticket.approvals.length ? <section><h3><CheckCircle2 size={17} />审批记录</h3>{ticket.approvals.map((approval) => <p key={approval.id}>{approval.reviewer} · {approval.decision}<br />{approval.comment}</p>)}</section> : null}
      </aside>
    </div>
  );
}

export function Status({ value }: { value: string }) {
  const labels: Record<string, string> = { new: "新建", in_progress: "处理中", waiting_approval: "待审批", resolved: "已解决", close: "已关闭", rejected: "已拒绝" };
  return <span className={`status status-${value}`}>{labels[value] ?? value}</span>;
}
