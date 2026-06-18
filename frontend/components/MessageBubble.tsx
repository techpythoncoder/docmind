"use client";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Brain, User, Zap, ChevronDown, ChevronUp, AlertCircle, RotateCcw, Clock } from "lucide-react";
import { useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import type { Message } from "@/components/ChatPanel";
import type { Source } from "@/lib/api";

// ── Markdown pre-processing ───────────────────────────────────────────────────

/**
 * Fixes common LLM markdown formatting issues before passing to ReactMarkdown:
 * 1. Code fences inside list items (no blank line before ```) break remark-parse,
 *    producing an empty <pre> block and the code content falling out as plain text.
 *    Fix: ensure every ``` fence has a blank line before it.
 * 2. Unclosed fences during streaming produce broken output.
 *    Fix: append a closing ``` when the open-fence count is odd.
 */
function preprocessMarkdown(md: string): string {
  const lines = md.split("\n");
  const result: string[] = [];
  let inCode = false;

  for (const line of lines) {
    const isFence = /^[ \t]*```/.test(line);
    if (isFence) {
      if (!inCode) {
        // Opening fence: ensure a blank line precedes it so remark-parse
        // doesn't treat it as inline content of the previous block/list item.
        if (result.length > 0 && result[result.length - 1].trim() !== "") {
          result.push("");
        }
        inCode = true;
      } else {
        // Closing fence: never add a blank line — doing so would make
        // remark-parse treat the closing ``` as a NEW opening fence, which
        // produces an empty <pre> block and the actual code falling out as
        // plain text, then items that follow getting swallowed into a rogue
        // code block.
        inCode = false;
      }
    }
    result.push(line);
  }

  // Streaming safety: if a fence was opened but never closed, close it.
  if (inCode) result.push("```");

  return result.join("\n");
}

// ── Markdown rendering components ─────────────────────────────────────────────

const mdComponents: Components = {
  p({ children }) {
    return <p className="mb-3 last:mb-0 leading-relaxed text-sm">{children}</p>;
  },
  pre({ children }) {
    return (
      <pre className="bg-zinc-900 border border-zinc-700 rounded-lg px-4 py-3 overflow-x-auto my-3 text-[13px] font-mono leading-relaxed whitespace-pre-wrap break-words">
        {children}
      </pre>
    );
  },
  code({ className, children, ...props }) {
    if (className) {
      // Fenced code block with language specifier — no extra wrapping, pre handles it
      return (
        <code className={`${className} font-mono text-[13px] text-zinc-200`} {...props}>
          {children}
        </code>
      );
    }
    const text = String(children ?? "");
    if (text.includes("\n")) {
      // Unlabeled fenced block — inside a <pre>, just inherit its styles
      return (
        <code className="font-mono text-[13px] text-zinc-200" {...props}>
          {children}
        </code>
      );
    }
    // True inline code
    return (
      <code
        className="bg-muted/70 border border-border/60 px-1.5 py-0.5 rounded-md text-[12px] font-mono text-foreground/90"
        {...props}
      >
        {children}
      </code>
    );
  },
  ol({ children }) {
    return <ol className="list-decimal list-outside pl-5 mb-3 space-y-1 text-sm">{children}</ol>;
  },
  ul({ children }) {
    return <ul className="list-disc list-outside pl-5 mb-3 space-y-1 text-sm">{children}</ul>;
  },
  li({ children }) {
    return <li className="leading-relaxed">{children}</li>;
  },
  strong({ children }) {
    return <strong className="font-semibold text-foreground">{children}</strong>;
  },
  em({ children }) {
    return <em className="italic text-foreground/80">{children}</em>;
  },
  h1({ children }) {
    return <h1 className="text-base font-bold mb-2 mt-4 first:mt-0 text-foreground">{children}</h1>;
  },
  h2({ children }) {
    return <h2 className="text-sm font-bold mb-2 mt-3 first:mt-0 text-foreground">{children}</h2>;
  },
  h3({ children }) {
    return <h3 className="text-sm font-semibold mb-1.5 mt-2 first:mt-0 text-foreground">{children}</h3>;
  },
  blockquote({ children }) {
    return (
      <blockquote className="border-l-2 border-primary/40 pl-3 my-2 text-muted-foreground italic text-sm">
        {children}
      </blockquote>
    );
  },
  hr() {
    return <hr className="border-border my-4" />;
  },
  a({ href, children }) {
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className="text-primary underline underline-offset-2 hover:text-primary/80">
        {children}
      </a>
    );
  },
};

// ── MessageBubble ─────────────────────────────────────────────────────────────

export function MessageBubble({ message, onRetry }: { message: Message; onRetry?: () => void }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="flex items-start gap-2 max-w-[80%]">
          <div className="bg-primary text-primary-foreground rounded-2xl rounded-tr-sm px-4 py-2.5 text-sm">
            {message.content}
          </div>
          <div className="shrink-0 w-7 h-7 rounded-full bg-secondary flex items-center justify-center mt-0.5">
            <User className="w-3.5 h-3.5 text-secondary-foreground" />
          </div>
        </div>
      </div>
    );
  }

  if (message.error) {
    const isRateLimit = message.errorKind === "rate_limit";
    return (
      <div className="flex justify-start">
        <div className="flex items-start gap-2 max-w-[90%] w-full">
          <div className={`shrink-0 w-7 h-7 rounded-full flex items-center justify-center mt-0.5 ${isRateLimit ? "bg-yellow-500/10" : "bg-destructive/10"}`}>
            <Brain className={`w-3.5 h-3.5 ${isRateLimit ? "text-yellow-500" : "text-destructive"}`} />
          </div>
          <div className={`rounded-2xl rounded-tl-sm px-4 py-3 flex items-start gap-3 border ${isRateLimit ? "bg-yellow-500/10 border-yellow-500/30" : "bg-destructive/10 border-destructive/30"}`}>
            {isRateLimit
              ? <Clock className="w-4 h-4 text-yellow-500 shrink-0 mt-0.5" />
              : <AlertCircle className="w-4 h-4 text-destructive shrink-0 mt-0.5" />}
            <div className="flex flex-col gap-1">
              <span className={`text-sm font-medium ${isRateLimit ? "text-yellow-500" : "text-destructive"}`}>
                {isRateLimit ? "Rate limit reached" : "Failed to get a response"}
              </span>
              {isRateLimit && message.errorDetail && (
                <span className="text-xs text-muted-foreground">{message.errorDetail}</span>
              )}
            </div>
            {onRetry && (
              <Button
                variant="ghost"
                size="sm"
                className={`h-7 text-xs gap-1.5 ml-auto shrink-0 ${isRateLimit ? "text-yellow-500 hover:text-yellow-500 hover:bg-yellow-500/10" : "text-destructive hover:text-destructive hover:bg-destructive/10"}`}
                onClick={onRetry}
              >
                <RotateCcw className="w-3 h-3" /> Retry
              </Button>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-start">
      <div className="flex items-start gap-2 max-w-[90%] w-full">
        <div className="shrink-0 w-7 h-7 rounded-full bg-primary/10 flex items-center justify-center mt-0.5">
          <Brain className="w-3.5 h-3.5 text-primary" />
        </div>
        <div className="flex-1 space-y-3">
          {/* Answer text */}
          <div className="bg-card border border-border rounded-2xl rounded-tl-sm px-4 py-3">
            {message.content ? (
              <div className="text-foreground [&>*:first-child]:mt-0 [&>*:last-child]:mb-0">
                <ReactMarkdown components={mdComponents}>
                  {preprocessMarkdown(message.content)}
                </ReactMarkdown>
              </div>
            ) : (
              <ThinkingDots />
            )}
            {message.streaming && message.content && (
              <span className="inline-block w-1.5 h-4 bg-primary ml-0.5 animate-pulse align-middle" />
            )}
          </div>

          {/* Metadata */}
          {!message.streaming && (
            <div className="flex items-center gap-2 flex-wrap">
              {message.cached && (
                <Badge variant="outline" className="text-xs gap-1 text-yellow-400 border-yellow-400/30">
                  <Zap className="w-2.5 h-2.5" /> Cached
                </Badge>
              )}
              {message.sources && message.sources.length > 0 && (
                <SourcesSection sources={message.sources} />
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Supporting components ─────────────────────────────────────────────────────

function ThinkingDots() {
  return (
    <div className="flex gap-1 py-1">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce"
          style={{ animationDelay: `${i * 150}ms` }}
        />
      ))}
    </div>
  );
}

function SourcesSection({ sources }: { sources: Source[] }) {
  const [open, setOpen] = useState(false);

  return (
    <div className="w-full">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors"
      >
        {open ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
        {sources.length} source{sources.length !== 1 ? "s" : ""}
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          {sources.map((src) => (
            <SourceCard key={src.rank} source={src} />
          ))}
        </div>
      )}
    </div>
  );
}

const DOC_TYPE_LABELS: Record<string, string> = {
  pdf: "PDF",
  docx: "DOCX",
  doc: "DOC",
  url: "URL",
  text: "Text",
};

function SourceCard({ source }: { source: Source }) {
  const [expanded, setExpanded] = useState(false);
  const scoreColor =
    source.rerank_score > 0.8
      ? "text-green-400"
      : source.rerank_score > 0.5
      ? "text-yellow-400"
      : "text-red-400";

  const displayName = source.filename ?? source.source;
  const typeLabel = DOC_TYPE_LABELS[source.doc_type] ?? source.doc_type.toUpperCase();
  const isUrl = source.doc_type === "url";

  return (
    <div className="border border-border rounded-lg p-3 text-xs space-y-1.5 bg-card/50">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="shrink-0 w-5 h-5 rounded-full bg-primary/10 text-primary flex items-center justify-center font-medium text-[10px]">
            {source.rank}
          </span>
          {/* Doc-type badge */}
          <span className="shrink-0 px-1.5 py-0.5 rounded text-[9px] font-semibold bg-muted text-muted-foreground uppercase tracking-wide">
            {typeLabel}
          </span>
          {/* Source name — break-all for URLs so long paths wrap instead of overflow */}
          <span className={`text-muted-foreground font-mono min-w-0 ${isUrl ? "break-all" : "truncate"}`}>
            {displayName}
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className={`font-mono ${scoreColor}`}>
            {(source.rerank_score * 100).toFixed(0)}%
          </span>
          <button
            onClick={() => setExpanded(!expanded)}
            className="text-muted-foreground hover:text-foreground"
          >
            {expanded ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
          </button>
        </div>
      </div>
      {expanded && (
        <p className="text-muted-foreground leading-relaxed border-t border-border pt-1.5">
          {source.text_preview}
        </p>
      )}
    </div>
  );
}
