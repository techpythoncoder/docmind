"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Send, StopCircle, Zap, Loader2, ChevronUp } from "lucide-react";
import { toast } from "sonner";
import { queryRAG, getChatHistory, type Source } from "@/lib/api";
import { MessageBubble } from "@/components/MessageBubble";


export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  cached?: boolean;
  streaming?: boolean;
  error?: boolean;
  errorKind?: "rate_limit" | "generic";
  errorDetail?: string;
  retryQuestion?: string;
}

interface ChatPanelProps {
  sessionId: string;
  isKnownSession: boolean;
  onSessionCreated: (id: string, title: string) => void;
}

export function ChatPanel({ sessionId, isKnownSession, onSessionCreated }: ChatPanelProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Pagination state for "load earlier messages"
  const [totalMessages, setTotalMessages] = useState(0);
  const [dbOffset, setDbOffset] = useState(0);
  const [loadingEarlier, setLoadingEarlier] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const loadingEarlierRef = useRef(false);

  // Reset and load history whenever the active session changes
  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setMessages([]);
    setInput("");
    setTotalMessages(0);
    setDbOffset(0);
    setLoading(false);

    if (!isKnownSession) return; // new unsaved session — show empty state

    setHistoryLoading(true);
    getChatHistory(sessionId, 0, 20)
      .then(({ messages: msgs, total }) => {
        setMessages(msgs.map((m, i) => ({
        id: `h-${i}`,
        role: m.role,
        content: m.content,
        sources: m.sources ?? undefined,
      })));
        setTotalMessages(total);
        setDbOffset(msgs.length);
      })
      .catch(() => toast.error("Failed to load history"))
      .finally(() => setHistoryLoading(false));
  }, [sessionId, isKnownSession]);

  // Auto-scroll to bottom on new messages — skip when prepending older ones
  useEffect(() => {
    if (!loadingEarlierRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
    loadingEarlierRef.current = false;
  }, [messages]);

  // Fetch older messages and prepend, preserving scroll position
  const loadEarlier = useCallback(async () => {
    if (loadingEarlier || dbOffset >= totalMessages) return;
    const container = scrollContainerRef.current;
    const prevScrollHeight = container?.scrollHeight ?? 0;
    loadingEarlierRef.current = true;
    setLoadingEarlier(true);
    const sid = sessionId;
    try {
      const { messages: earlier, total } = await getChatHistory(sid, dbOffset, 20);
      setMessages((prev) => [
        ...earlier.map((m, i) => ({
          id: `e-${dbOffset}-${i}`,
          role: m.role as "user" | "assistant",
          content: m.content,
        })),
        ...prev,
      ]);
      setDbOffset((prev) => prev + earlier.length);
      setTotalMessages(total);
      requestAnimationFrame(() => {
        if (container) container.scrollTop = container.scrollHeight - prevScrollHeight;
      });
    } catch {
      toast.error("Failed to load earlier messages");
      loadingEarlierRef.current = false;
    } finally {
      setLoadingEarlier(false);
    }
  }, [loadingEarlier, dbOffset, totalMessages, sessionId]);

  const runQuery = useCallback(async (
    question: string,
    sid: string,
    assistantId: string,
    updateCounts = false,
  ) => {
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    try {
      const { sources, cached } = await queryRAG(
        question,
        sid,
        (token) => setMessages((prev) =>
          prev.map((m) => m.id === assistantId ? { ...m, content: m.content + token } : m)
        ),
        ctrl.signal,
      );
      setMessages((prev) =>
        prev.map((m) => m.id === assistantId ? { ...m, streaming: false, sources, cached } : m)
      );
      if (updateCounts) {
        setDbOffset((prev) => prev + 2);
        setTotalMessages((prev) => prev + 2);
        const title = question.length > 60 ? question.slice(0, 60) + "…" : question;
        onSessionCreated(sid, title);
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name === "AbortError") return;
      const msg = err instanceof Error ? err.message : "";
      const isRateLimit = msg.startsWith("rate_limit:");
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                streaming: false,
                error: true,
                content: "",
                retryQuestion: question,
                errorKind: isRateLimit ? "rate_limit" : "generic",
                errorDetail: isRateLimit ? msg.slice("rate_limit:".length).trim() : undefined,
              }
            : m
        )
      );
    } finally {
      setLoading(false);
      abortRef.current = null;
    }
  }, [onSessionCreated]);

  const send = useCallback(async () => {
    const question = input.trim();
    if (!question || loading) return;
    const sid = sessionId;
    const userMsgId = crypto.randomUUID();
    const assistantId = crypto.randomUUID();
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: question },
      { id: assistantId, role: "assistant", content: "", streaming: true },
    ]);
    setInput("");
    await runQuery(question, sid, assistantId, true);
  }, [input, loading, sessionId, runQuery]);

  const retry = useCallback(async (errorMsgId: string, question: string) => {
    if (loading) return;
    const sid = sessionId;
    const newAssistantId = crypto.randomUUID();
    setMessages((prev) =>
      prev.map((m) =>
        m.id === errorMsgId
          ? { id: newAssistantId, role: "assistant" as const, content: "", streaming: true }
          : m
      )
    );
    await runQuery(question, sid, newAssistantId);
  }, [loading, sessionId, runQuery]);

  const stop = () => {
    abortRef.current?.abort();
    setLoading(false);
    setMessages((prev) => prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)));
  };

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
  };

  const hasEarlier = dbOffset < totalMessages;

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      {/* Messages */}
      <div ref={scrollContainerRef} className="flex-1 overflow-y-auto flex flex-col px-4 py-4">
        {historyLoading ? (
          <div className="flex-1 flex items-center justify-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="w-4 h-4 animate-spin" /> Loading…
          </div>
        ) : messages.length === 0 ? (
          <div className="flex-1 flex items-center justify-center">
            <EmptyState />
          </div>
        ) : (
          <div className="max-w-3xl mx-auto w-full space-y-6 pb-4">
            {hasEarlier && (
              <div className="flex justify-center pt-1 pb-2">
                <Button
                  variant="ghost"
                  size="sm"
                  className="text-xs gap-1.5 text-muted-foreground hover:text-foreground h-7"
                  onClick={loadEarlier}
                  disabled={loadingEarlier}
                >
                  {loadingEarlier
                    ? <Loader2 className="w-3 h-3 animate-spin" />
                    : <ChevronUp className="w-3 h-3" />}
                  Load earlier messages
                </Button>
              </div>
            )}
            {messages.map((msg) => (
              <MessageBubble
                key={msg.id}
                message={msg}
                onRetry={msg.error && msg.retryQuestion
                  ? () => retry(msg.id, msg.retryQuestion!)
                  : undefined}
              />
            ))}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* Input bar */}
      <div className="border-t border-border px-4 py-3 shrink-0">
        <div className="max-w-3xl mx-auto flex items-end gap-2">
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKey}
            placeholder="Ask a question about your documents… (Enter to send)"
            rows={1}
            className="resize-none min-h-[42px] max-h-[200px] text-sm"
            disabled={loading}
          />
          {loading ? (
            <Button size="icon" variant="destructive" onClick={stop} className="h-9 w-9 shrink-0">
              <StopCircle className="w-4 h-4" />
            </Button>
          ) : (
            <Button size="icon" onClick={send} disabled={!input.trim()} className="h-9 w-9 shrink-0">
              <Send className="w-4 h-4" />
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

function EmptyState() {
  return (
    <div className="flex flex-col items-center justify-center text-center py-8">
      <div className="w-12 h-12 rounded-full bg-primary/10 flex items-center justify-center mb-4">
        <Zap className="w-6 h-6 text-primary" />
      </div>
      <h2 className="text-lg font-semibold mb-1">Ask anything</h2>
      <p className="text-sm text-muted-foreground max-w-sm">
        Questions are answered using your ingested documents. Add documents in the{" "}
        <strong>Add Documents</strong> tab first.
      </p>
    </div>
  );
}
