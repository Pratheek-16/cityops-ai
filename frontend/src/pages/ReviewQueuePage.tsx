import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  Languages,
  Lock,
  PencilLine,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { apiFetch, getAuthMeta, getToken } from "../api";
import type { ReviewItem } from "../types";

export function ReviewQueuePage({ onAuthChange }: { onAuthChange?: () => void }) {
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [showOriginal, setShowOriginal] = useState(true);
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");

  const signedIn = Boolean(getToken());
  const { role } = getAuthMeta();
  const canApprove = signedIn && (role === "Admin" || role === "Operator");

  const load = () => {
    apiFetch<ReviewItem[]>("/reviews").then(setItems).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const act = async (
    ticketId: string,
    decision: "approved" | "edited" | "rejected" | "merge" | "keep_separate",
  ) => {
    setErrorMsg("");
    setStatusMsg("");
    try {
      await apiFetch(`/reviews/${ticketId}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
      setStatusMsg(`Ticket ${ticketId.slice(0, 8)}… marked as ${decision.replace("_", " ")}.`);
      load();
      onAuthChange?.();
    } catch (e) {
      const msg = String(e);
      if (msg.includes("409")) {
        setErrorMsg("Conflict: this ticket was already decided or modified by another operator. Refreshing list.");
        load();
      } else {
        setErrorMsg(msg);
      }
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
            Human-in-the-loop review queue
          </h1>
          <p className="text-xs text-light-on-surface-variant mt-0.5">
            Verify P1 emergencies, low-confidence classifications, and conflicting policy routes.
          </p>
        </div>
        <button onClick={() => setShowOriginal((v) => !v)} className="btn-ghost">
          <Languages className="w-3.5 h-3.5 text-light-primary" />
          {showOriginal ? "Side-by-side view" : "English only"}
        </button>
      </div>

      {!canApprove && (
        <div className="civic-card p-3.5 border-amber-200 bg-warning-bg flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 text-warning">
            <Lock className="w-4 h-4 shrink-0" />
            <span>
              Sign in as <strong>Admin</strong> or <strong>Operator</strong> using the{" "}
              <strong>Sign in</strong> button in the sidebar to approve or reject tickets.
            </span>
          </div>
          <Link
            to="/admin"
            className="px-3 py-1 rounded-full bg-light-surface border border-amber-300 text-warning font-semibold hover:bg-amber-50"
          >
            Go to Admin login →
          </Link>
        </div>
      )}

      {statusMsg && (
        <div className="text-xs text-success bg-success-bg border border-emerald-200 rounded-xl px-4 py-2.5 font-medium">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-xl px-4 py-2.5 font-medium">
          {errorMsg}
        </div>
      )}

      {items.length === 0 ? (
        <div className="civic-card p-12 text-center space-y-2">
          <ShieldCheck className="w-8 h-8 text-success mx-auto" />
          <div className="text-sm font-semibold text-light-on-surface">All caught up</div>
          <div className="text-xs text-light-on-surface-variant">
            No pending human-in-the-loop reviews.
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <div key={item.ticket_id} className="civic-card p-5 space-y-3.5">
              <div className="flex flex-wrap justify-between items-center gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="px-2.5 py-0.5 rounded-full bg-p1-bg border border-p1-border text-p1-text font-semibold">
                    {item.priority}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-info-bg border border-sky-200 text-info uppercase font-semibold font-mono text-[11px]">
                    {item.detected_language}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-light-primary-container border border-light-primary/20 text-light-on-primary-container font-semibold">
                    via {item.source || "other"}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-light-surface-container text-light-on-surface font-semibold">
                    {item.department || "escalated"}
                  </span>
                </div>
                <span className="text-[11px] font-mono text-light-outline">{item.ticket_id}</span>
              </div>

              <div className={`grid gap-3 ${showOriginal ? "md:grid-cols-2" : "grid-cols-1"}`}>
                {showOriginal && (
                  <div className="civic-well p-3.5 text-xs space-y-1">
                    <div className="text-[11px] font-semibold text-light-on-surface-variant">
                      Original complaint ({item.detected_language})
                    </div>
                    <div className="text-light-on-surface leading-relaxed">{item.original_text}</div>
                  </div>
                )}
                <div className="civic-well p-3.5 text-xs space-y-1">
                  <div className="text-[11px] font-semibold text-light-primary">
                    English translation (machine-generated)
                  </div>
                  <div className="text-light-on-surface leading-relaxed">
                    {item.english_translation}
                  </div>
                </div>
              </div>

              {item.cited_policy && (
                <div className="text-xs bg-light-primary-container/60 border border-light-primary/20 rounded-xl p-3 text-light-on-surface">
                  <span className="font-mono font-semibold text-light-on-primary-container">
                    {item.cited_policy.policy_id}
                  </span>{" "}
                  ({item.cited_policy.section}): {item.cited_policy.snippet}
                </div>
              )}

              {item.priority_reasons && item.priority_reasons.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {item.priority_reasons.map((r, i) => (
                    <span
                      key={i}
                      className="text-[11px] px-2.5 py-0.5 rounded-full bg-light-surface-container border border-light-outline-variant text-light-on-surface-variant"
                    >
                      {r}
                    </span>
                  ))}
                </div>
              )}

              {item.pending_merge_of && (
                <div className="text-xs bg-amber-50 border border-amber-200 rounded-xl p-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="text-amber-900">
                    <strong>Possible duplicate (gray zone):</strong> candidate incident{" "}
                    <span className="font-mono">{item.pending_merge_of.slice(0, 8)}…</span>
                    {typeof item.merge_similarity === "number"
                      ? ` (similarity ${(item.merge_similarity * 100).toFixed(0)}%)`
                      : ""}
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => act(item.ticket_id, "merge")}
                      className="px-3 py-1.5 rounded-full bg-light-primary text-white font-semibold text-[11px] hover:opacity-90"
                    >
                      Merge
                    </button>
                    <button
                      onClick={() => act(item.ticket_id, "keep_separate")}
                      className="px-3 py-1.5 rounded-full bg-light-surface border border-amber-300 text-amber-900 font-semibold text-[11px] hover:bg-amber-100"
                    >
                      Keep separate
                    </button>
                  </div>
                </div>
              )}

              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  onClick={() => act(item.ticket_id, "approved")}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-success hover:bg-emerald-800 text-white text-xs font-semibold transition"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Approve demo dispatch
                </button>
                <button
                  onClick={() => act(item.ticket_id, "edited")}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-warning hover:bg-amber-800 text-white text-xs font-semibold transition"
                >
                  <PencilLine className="w-3.5 h-3.5" />
                  Edit &amp; approve
                </button>
                <button
                  onClick={() => act(item.ticket_id, "rejected")}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-p1-bg hover:bg-red-100 border border-p1-border text-p1-text text-xs font-semibold transition"
                >
                  <XCircle className="w-3.5 h-3.5" />
                  Reject
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
