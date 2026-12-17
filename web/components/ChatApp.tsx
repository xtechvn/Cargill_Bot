"use client";

import { useEffect, useMemo, useState } from "react";

type Msg = {
  role: "user" | "assistant" | "tool";
  content: string;
  tool_calls?: { name: string; args: Record<string, unknown> }[];
  name?: string;
};

type Pending = {
  request_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
};

export function ChatApp() {
  const threadId = useMemo(() => crypto.randomUUID(), []);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [pending, setPending] = useState<Pending[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [autoApprove, setAutoApprove] = useState(false);
  const [sampleMode, setSampleMode] = useState(true);
  const [viewer, setViewer] = useState<string>("…");

  useEffect(() => {
    void fetch("/api/me")
      .then((r) => r.json())
      .then((d: { name?: string; simulated?: boolean }) => {
        setViewer(d.name ? `${d.name}${d.simulated ? " (dev)" : ""}` : "Người dùng");
      })
      .catch(() => setViewer("Người dùng"));
  }, []);

  async function send() {
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setBusy(true);
    setMessages((m) => [...m, { role: "user", content: text }]);
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          message: text,
          thread_id: threadId,
          auto_approve: autoApprove,
        }),
      });
      const data = await res.json();
      setSampleMode(Boolean(data.sample_mode));
      setMessages((m) => [...m, ...(data.messages ?? [])]);
      setPending(data.pending_writes ?? []);
    } finally {
      setBusy(false);
    }
  }

  async function resume(
    decisions: {
      kind: "approve" | "reject" | "edit";
      request_id: string;
      reason?: string;
      arguments?: Record<string, unknown>;
    }[],
  ) {
    setBusy(true);
    setPending([]);
    try {
      const res = await fetch("/api/resume", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ thread_id: threadId, decisions }),
      });
      const data = await res.json();
      setMessages((m) => [...m, ...(data.messages ?? [])]);
      setPending(data.pending_writes ?? []);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ maxWidth: 820, margin: "0 auto", padding: "1rem 1rem 7rem" }}>
      <header
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: "1.25rem",
          gap: "1rem",
        }}
      >
        <div style={{ display: "flex", gap: "0.75rem", alignItems: "center" }}>
          <div
            style={{
              width: 40,
              height: 40,
              borderRadius: 8,
              background: "var(--accent)",
              color: "white",
              display: "grid",
              placeItems: "center",
              fontWeight: 700,
            }}
          >
            Xe
          </div>
          <div>
            <div style={{ fontWeight: 600 }}>Trợ lý Cường</div>
            <div style={{ color: "var(--muted)", fontSize: 14 }}>
              Quản lý xe · nhà máy cám · {viewer}
            </div>
          </div>
        </div>
        <label style={{ display: "flex", gap: 8, alignItems: "center", color: "var(--muted)" }}>
          <input
            type="checkbox"
            checked={autoApprove}
            onChange={(e) => setAutoApprove(e.target.checked)}
          />
          Tự duyệt ghi
        </label>
      </header>

      {messages.length === 0 && (
        <section style={{ padding: "1.5rem 0 1rem", animation: "rise .7s ease both" }}>
          <h1
            style={{
              fontFamily: "var(--font-display)",
              fontSize: "clamp(2rem,5vw,3rem)",
              margin: "0 0 .4rem",
              fontWeight: 600,
            }}
          >
            Trợ lý Cường
          </h1>
          <p style={{ margin: 0, color: "var(--muted)", maxWidth: "36rem" }}>
            Hỏi xe, tài xế, chuyến giao cám, bảo dưỡng. Thao tác ghi sẽ dừng để bạn duyệt.
            {sampleMode ? " Đang chạy dữ liệu mẫu (chưa cần LLM key)." : ""}
          </p>
        </section>
      )}

      <div style={{ display: "grid", gap: "0.85rem" }}>
        {messages.map((m, i) => (
          <article
            key={`${i}-${m.role}`}
            style={{
              padding: "0.9rem 1rem",
              border: "1px solid var(--line)",
              background: "var(--panel)",
              boxShadow: "var(--shadow)",
              borderLeft: `3px solid ${
                m.role === "user" ? "var(--ink)" : m.role === "tool" ? "#7a746c" : "var(--accent)"
              }`,
            }}
          >
            <div
              style={{
                fontSize: 12,
                letterSpacing: "0.06em",
                textTransform: "uppercase",
                color: "var(--muted)",
                marginBottom: 6,
              }}
            >
              {m.role}
              {m.name ? ` · ${m.name}` : ""}
            </div>
            <pre
              style={{
                margin: 0,
                whiteSpace: "pre-wrap",
                fontFamily: m.role === "tool" ? "ui-monospace, monospace" : "inherit",
                fontSize: m.role === "tool" ? 13 : 15,
              }}
            >
              {m.content ||
                (m.tool_calls
                  ? m.tool_calls
                      .map((t) => `🔧 ${t.name}(${JSON.stringify(t.args)})`)
                      .join("\n")
                  : "")}
            </pre>
          </article>
        ))}

        {pending.map((pw) => (
          <div
            key={pw.request_id}
            style={{
              border: "1px solid rgba(154,91,0,.35)",
              background: "rgba(255,244,220,.92)",
              padding: "1rem",
            }}
          >
            <h3 style={{ margin: "0 0 .5rem", fontSize: 16 }}>Cần duyệt: {pw.tool_name}</h3>
            <pre
              style={{
                whiteSpace: "pre-wrap",
                background: "rgba(255,255,255,.7)",
                padding: "0.75rem",
                border: "1px solid var(--line)",
                fontSize: 13,
              }}
            >
              {JSON.stringify(pw.arguments, null, 2)}
            </pre>
            <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
              <button
                style={{ background: "var(--ok)", color: "white", border: 0, padding: "8px 14px" }}
                onClick={() => resume([{ kind: "approve", request_id: pw.request_id }])}
              >
                Duyệt
              </button>
              <button
                style={{
                  background: "var(--accent-deep)",
                  color: "white",
                  border: 0,
                  padding: "8px 14px",
                }}
                onClick={() =>
                  resume([
                    {
                      kind: "reject",
                      request_id: pw.request_id,
                      reason: "Người dùng từ chối",
                    },
                  ])
                }
              >
                Từ chối
              </button>
              <button
                style={{ background: "var(--ink)", color: "white", border: 0, padding: "8px 14px" }}
                onClick={() => {
                  const raw = prompt("JSON arguments", JSON.stringify(pw.arguments, null, 2));
                  if (!raw) return;
                  try {
                    resume([
                      {
                        kind: "edit",
                        request_id: pw.request_id,
                        arguments: JSON.parse(raw) as Record<string, unknown>,
                      },
                    ]);
                  } catch {
                    alert("JSON không hợp lệ");
                  }
                }}
              >
                Sửa args
              </button>
            </div>
          </div>
        ))}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
        style={{
          position: "fixed",
          left: "50%",
          transform: "translateX(-50%)",
          bottom: 16,
          width: "min(820px, calc(100% - 1.5rem))",
          display: "grid",
          gridTemplateColumns: "1fr auto",
          gap: 8,
          padding: 8,
          background: "rgba(255,252,248,.92)",
          border: "1px solid var(--line)",
          boxShadow: "var(--shadow)",
          backdropFilter: "blur(12px)",
        }}
      >
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          rows={1}
          placeholder="Ví dụ: Liệt kê xe đang hoạt động…"
          style={{
            border: 0,
            outline: "none",
            resize: "none",
            padding: "10px 12px",
            background: "transparent",
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <button
          type="submit"
          disabled={busy}
          style={{
            background: "var(--accent)",
            color: "white",
            border: 0,
            fontWeight: 600,
            minWidth: 80,
            opacity: busy ? 0.55 : 1,
          }}
        >
          Gửi
        </button>
      </form>
    </div>
  );
}
