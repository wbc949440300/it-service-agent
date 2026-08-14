export type Role = "requester" | "support_agent" | "approver" | "admin";

export interface User {
  id: string;
  email: string;
  full_name: string;
  department: string | null;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface Ticket {
  id: string;
  requester: string;
  title: string;
  description: string;
  department: string | null;
  category: string;
  priority: string;
  status: string;
  assigned_team: string;
  needs_human_review: boolean;
  summary: string;
  attachments: string[];
  knowledge: {
    recommendation?: string;
    citations?: Array<{ source: string; title: string; section: string; quote: string }>;
  } | null;
  created_at: string;
  updated_at: string;
  comments: Array<{ id: number; author: string; content: string; created_at: string }>;
  approvals: Array<{ id: number; reviewer: string; decision: string; comment: string; created_at: string }>;
}

export interface WorkflowRun {
  thread_id: string;
  run_id: string;
  ticket_id: string | null;
  status: string;
  interrupt: {
    risk_level?: string;
    reasons?: string[];
    detected_operations?: string[];
  } | null;
  created_at: string;
  updated_at: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
