"use client";

import { useEffect, useState, useCallback } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
  DialogDescription,
} from "@/components/ui/dialog";
import {
  FileText,
  Globe,
  AlignLeft,
  Trash2,
  Loader2,
  RefreshCw,
  FolderOpen,
  Eye,
  ExternalLink,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { toast } from "sonner";
import { listDocuments, deleteDocument, previewDocument, getDocumentFileUrl, downloadDocumentRaw, type DocumentItem, type StorageInfo } from "@/lib/api";
import { type AuthUser } from "@/lib/auth";

// ── Helpers ───────────────────────────────────────────────────────────────────

function isURL(source: string) {
  return source.startsWith("http://") || source.startsWith("https://");
}

function DocTypeIcon({ type }: { type: string }) {
  if (type === "pdf" || type === "docx" || type === "doc")
    return <FileText className="w-3.5 h-3.5 text-orange-400" />;
  if (type === "url")
    return <Globe className="w-3.5 h-3.5 text-blue-400" />;
  return <AlignLeft className="w-3.5 h-3.5 text-purple-400" />;
}

function typeLabel(type: string) {
  if (type === "url") return "URL";
  if (type === "pdf") return "PDF";
  if (type === "docx" || type === "doc") return "DOCX";
  return "Text";
}

// ── Storage meter ─────────────────────────────────────────────────────────────

function StorageMeter({ storage }: { storage: StorageInfo }) {
  const pct = Math.min(storage.used_pct, 100);
  const barColor =
    pct >= 95 ? "bg-red-500" : pct >= 75 ? "bg-yellow-500" : "bg-primary";
  const textColor =
    pct >= 95 ? "text-red-400" : pct >= 75 ? "text-yellow-400" : "text-muted-foreground";

  return (
    <div className="rounded-lg border border-border bg-card/50 px-4 py-3 space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-foreground">Storage</span>
        <span className={`font-mono tabular-nums ${textColor}`}>
          {storage.used_chunks.toLocaleString()} / {storage.max_chunks.toLocaleString()} chunks
          &nbsp;·&nbsp;{pct.toFixed(1)}%
        </span>
      </div>
      {/* Progress bar */}
      <div className="w-full h-1.5 rounded-full bg-muted overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${barColor}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      {pct >= 95 && (
        <p className="text-[10px] text-red-400">
          Storage almost full — delete documents before uploading more.
        </p>
      )}
      {pct >= 75 && pct < 95 && (
        <p className="text-[10px] text-yellow-400">
          Storage is getting full. Consider deleting old documents.
        </p>
      )}
    </div>
  );
}

// ── Confirm delete dialog ─────────────────────────────────────────────────────

function ConfirmDeleteDialog({
  doc,
  open,
  onConfirm,
  onCancel,
  loading,
}: {
  doc: DocumentItem | null;
  open: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  loading: boolean;
}) {
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onCancel()}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-red-400">
            <Trash2 className="w-4 h-4" /> Delete Document
          </DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground pt-1 space-y-2">
            <span className="block">Are you sure you want to delete:</span>
            <span className="block font-medium text-foreground break-all bg-muted/40 rounded px-2 py-1 text-xs">
              {doc?.display_name}
            </span>
            <span className="block">
              This will remove all <strong>{doc?.chunk_count}</strong> indexed sections and cannot be undone.
            </span>
          </DialogDescription>
        </DialogHeader>
        <DialogFooter className="gap-2 mt-2">
          <Button variant="ghost" size="sm" onClick={onCancel} disabled={loading}>
            Cancel
          </Button>
          <Button variant="destructive" size="sm" onClick={onConfirm} disabled={loading} className="gap-1.5">
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
            Delete
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ── Preview dialog ────────────────────────────────────────────────────────────

function PreviewDialog({
  doc,
  open,
  onClose,
}: {
  doc: DocumentItem | null;
  open: boolean;
  onClose: () => void;
}) {
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [docxHtml, setDocxHtml] = useState<string | null>(null);
  const [chunks, setChunks] = useState<{ index: number; text: string }[]>([]);
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState<"file" | "text">("file");

  const isFile = doc ? ["pdf", "docx", "doc"].includes(doc.doc_type) : false;
  const isPdf = doc?.doc_type === "pdf";
  const isDocx = doc ? ["docx", "doc"].includes(doc.doc_type) : false;

  const loadChunks = (source: string) => {
    setLoading(true);
    previewDocument(source)
      .then((r) => setChunks(r.chunks))
      .catch(() => toast.error("Failed to load preview"))
      .finally(() => setLoading(false));
  };

  const loadDocx = async (source: string) => {
    setLoading(true);
    try {
      // Fetch via backend proxy to avoid B2 CORS restrictions on direct fetch()
      const [buffer, presignedUrl] = await Promise.all([
        downloadDocumentRaw(source),
        getDocumentFileUrl(source).catch(() => null),
      ]);
      if (presignedUrl) setFileUrl(presignedUrl); // store for download link

      const mammoth = await import("mammoth");
      const result = await mammoth.convertToHtml({ arrayBuffer: buffer });
      setDocxHtml(result.value);
    } catch (err) {
      toast.error(`Could not render DOCX: ${err instanceof Error ? err.message : "unknown error"}`);
      setMode("text");
      loadChunks(source);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!doc || !open) return;
    setFileUrl(null);
    setDocxHtml(null);
    setChunks([]);

    if (isFile && isPdf) {
      setMode("file");
      setLoading(true);
      getDocumentFileUrl(doc.source)
        .then(setFileUrl)
        .catch(() => { setMode("text"); loadChunks(doc.source); })
        .finally(() => setLoading(false));
    } else if (isFile && isDocx) {
      setMode("file");
      loadDocx(doc.source);
    } else {
      setMode("text");
      loadChunks(doc.source);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc?.source, open]);

  const switchToFile = () => {
    setMode("file");
    if (isPdf && !fileUrl) {
      setLoading(true);
      getDocumentFileUrl(doc!.source).then(setFileUrl).finally(() => setLoading(false));
    } else if (isDocx && !docxHtml) {
      loadDocx(doc!.source);
    }
  };

  const switchToText = () => {
    setMode("text");
    if (!chunks.length) loadChunks(doc!.source);
  };

  if (!doc) return null;

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-4xl h-[90vh] flex flex-col p-0 gap-0">
        {/* Header */}
        <DialogHeader className="px-5 py-3 border-b border-border shrink-0">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 min-w-0">
              <DocTypeIcon type={doc.doc_type} />
              <DialogTitle className="text-sm font-semibold truncate">{doc.display_name}</DialogTitle>
              <Badge variant="outline" className="text-[10px] uppercase shrink-0">{typeLabel(doc.doc_type)}</Badge>
            </div>
            <div className="flex items-center gap-2 shrink-0 ml-4">
              {isURL(doc.source) && (
                <a href={doc.source} target="_blank" rel="noopener noreferrer"
                  className="flex items-center gap-1 text-xs text-blue-400 hover:underline">
                  <ExternalLink className="w-3 h-3" /> Open URL
                </a>
              )}
              {isFile && fileUrl && (
                <a
                  href={fileUrl}
                  download={doc.display_name}
                  className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
                  title="Download original file"
                >
                  <ExternalLink className="w-3 h-3" /> Download
                </a>
              )}
              {isFile && (
                <div className="flex gap-1">
                  <Button size="sm" variant={mode === "file" ? "secondary" : "ghost"}
                    className="h-6 text-[10px] px-2" onClick={switchToFile}>
                    Full View
                  </Button>
                  <Button size="sm" variant={mode === "text" ? "secondary" : "ghost"}
                    className="h-6 text-[10px] px-2" onClick={switchToText}>
                    Sections
                  </Button>
                </div>
              )}
            </div>
          </div>
          <p className="text-[10px] text-muted-foreground">{doc.chunk_count} section{doc.chunk_count !== 1 ? "s" : ""} indexed</p>
        </DialogHeader>

        {/* Body */}
        <div className="flex-1 min-h-0 overflow-hidden">
          {loading ? (
            <div className="flex items-center justify-center h-full gap-2 text-sm text-muted-foreground">
              <Loader2 className="w-4 h-4 animate-spin" /> Loading…
            </div>
          ) : mode === "file" && fileUrl && isPdf ? (
            <iframe src={fileUrl} className="w-full h-full border-0" title={doc.display_name} />
          ) : mode === "file" && docxHtml ? (
            /* DOCX rendered as HTML — paper-style document */
            <div className="h-full overflow-y-auto bg-[#e8e8e8] dark:bg-zinc-800">
              <div className="max-w-3xl mx-auto my-6 px-2">
                <div className="bg-white rounded shadow-md px-14 py-12 min-h-[600px]">
                  <div
                    className="docx-viewer"
                    dangerouslySetInnerHTML={{ __html: docxHtml }}
                  />
                </div>
              </div>
            </div>
          ) : (
            <ScrollArea className="h-full px-5 py-4">
              {chunks.length === 0 ? (
                <p className="text-sm text-muted-foreground text-center py-12">No content available.</p>
              ) : (
                <div className="space-y-3">
                  {chunks.map((c) => (
                    <div key={c.index} className="rounded-lg border border-border bg-card/50 p-3">
                      <p className="text-[10px] text-muted-foreground mb-1.5 font-mono">Section {c.index + 1}</p>
                      <p className="text-xs leading-relaxed text-foreground/90 whitespace-pre-wrap">{c.text}</p>
                    </div>
                  ))}
                </div>
              )}
            </ScrollArea>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

// ── Main panel ────────────────────────────────────────────────────────────────

const PAGE_SIZE = 10;

export function DocumentsPanel({ user }: { user: AuthUser }) {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [storage, setStorage] = useState<StorageInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState(false);
  const [confirmDoc, setConfirmDoc] = useState<DocumentItem | null>(null);
  const [preview, setPreview] = useState<DocumentItem | null>(null);
  const [page, setPage] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await listDocuments();
      setDocs(res.documents);
      setStorage(res.storage);
    } catch {
      toast.error("Failed to load documents");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Reset to first page whenever doc count changes (after load, delete)
  useEffect(() => { setPage(0); }, [docs.length]);

  const handleDelete = async () => {
    if (!confirmDoc) return;
    setDeleting(true);
    try {
      await deleteDocument(confirmDoc.source);
      const label = confirmDoc.display_name.length > 32
        ? confirmDoc.display_name.slice(0, 32) + "…"
        : confirmDoc.display_name;
      toast.success(`"${label}" deleted`);
      setDocs((prev) => prev.filter((d) => d.source !== confirmDoc.source));
      setConfirmDoc(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setDeleting(false);
    }
  };

  const isAdmin = user.role === "admin";
  const totalPages = Math.ceil(docs.length / PAGE_SIZE);
  const pageDocs = docs.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

  return (
    <>
      <PreviewDialog doc={preview} open={!!preview} onClose={() => setPreview(null)} />
      <ConfirmDeleteDialog
        doc={confirmDoc}
        open={!!confirmDoc}
        onConfirm={handleDelete}
        onCancel={() => setConfirmDoc(null)}
        loading={deleting}
      />

      <div className="max-w-4xl mx-auto px-4 py-6 space-y-4">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold">
              {isAdmin ? "All Documents" : "My Documents"}
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              {isAdmin
                ? "Every document indexed in the system."
                : "Documents you have uploaded and indexed."}
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={load} disabled={loading} className="gap-1.5 text-xs h-7">
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>

        {/* Storage meter — shown for non-admin users only */}
        {!isAdmin && storage && <StorageMeter storage={storage} />}

        {/* Table */}
        {loading ? (
          <div className="flex items-center justify-center py-20 gap-2 text-sm text-muted-foreground">
            <Loader2 className="w-4 h-4 animate-spin" /> Loading…
          </div>
        ) : docs.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 gap-3 text-center">
            <FolderOpen className="w-10 h-10 text-muted-foreground/30" />
            <p className="text-sm text-muted-foreground">No documents yet.</p>
            <p className="text-xs text-muted-foreground/60">
              Go to <strong>Add Documents</strong> to upload a file, paste a URL, or add raw text.
            </p>
          </div>
        ) : (
          <div className="rounded-lg border border-border overflow-hidden">
            {/* Table head — fixed column widths match the rows exactly */}
            <div className={`flex items-center text-[10px] font-semibold uppercase tracking-wide text-muted-foreground bg-muted/30 px-4 py-2 border-b border-border gap-3`}>
              <span className="w-4 shrink-0" />
              <span className="flex-1 min-w-0">Name</span>
              {isAdmin && <span className="w-28 shrink-0">Owner</span>}
              <span className="w-16 shrink-0 text-center">Sections</span>
              <span className="w-14 shrink-0 text-center">Preview</span>
              <span className="w-14 shrink-0 text-center">Delete</span>
            </div>

            {/* Rows */}
            {pageDocs.map((doc, i) => (
              <div
                key={doc.source}
                className={`flex items-center px-4 py-3 text-xs gap-3 ${i !== pageDocs.length - 1 ? "border-b border-border" : ""} hover:bg-card/60 transition-colors`}
              >
                {/* Type icon */}
                <div className="w-4 shrink-0 flex justify-center">
                  <DocTypeIcon type={doc.doc_type} />
                </div>

                {/* Name */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-medium" title={doc.display_name}>
                      {doc.display_name}
                    </span>
                    <Badge variant="outline" className="text-[10px] uppercase shrink-0">
                      {typeLabel(doc.doc_type)}
                    </Badge>
                  </div>
                  {isURL(doc.source) && (
                    <a
                      href={doc.source}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center gap-1 text-[10px] text-blue-400 hover:underline mt-0.5 w-fit"
                    >
                      <ExternalLink className="w-2.5 h-2.5" />
                      {doc.source.length > 60 ? doc.source.slice(0, 60) + "…" : doc.source}
                    </a>
                  )}
                </div>

                {/* Owner (admin only) */}
                {isAdmin && (
                  <span className="w-28 shrink-0 text-[10px] text-muted-foreground font-mono truncate" title={doc.owner ?? ""}>
                    {doc.owner ?? "—"}
                  </span>
                )}

                {/* Sections */}
                <div className="w-16 shrink-0 flex justify-center">
                  <Badge variant="secondary" className="text-[10px]">
                    {doc.chunk_count}
                  </Badge>
                </div>

                {/* Preview */}
                <div className="w-14 shrink-0 flex justify-center">
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-6 w-6 text-muted-foreground hover:text-primary"
                    onClick={() => setPreview(doc)}
                    title="Preview content"
                  >
                    <Eye className="w-3.5 h-3.5" />
                  </Button>
                </div>

                {/* Delete */}
                <div className="w-14 shrink-0 flex justify-center">
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-6 w-6 text-muted-foreground hover:text-red-400 hover:bg-red-400/10"
                    onClick={() => setConfirmDoc(doc)}
                    title="Delete document"
                  >
                    <Trash2 className="w-3 h-3" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}

        {docs.length > 0 && (
          <div className="flex items-center justify-between">
            <p className="text-[10px] text-muted-foreground">
              {docs.length} document{docs.length !== 1 ? "s" : ""} · {docs.reduce((s, d) => s + d.chunk_count, 0)} total sections
            </p>

            {totalPages > 1 && (
              <div className="flex items-center gap-1.5">
                <Button
                  variant="outline"
                  size="icon"
                  className="h-6 w-6"
                  onClick={() => setPage((p) => p - 1)}
                  disabled={page === 0}
                >
                  <ChevronLeft className="w-3 h-3" />
                </Button>
                <span className="text-[10px] text-muted-foreground tabular-nums">
                  {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, docs.length)} of {docs.length}
                </span>
                <Button
                  variant="outline"
                  size="icon"
                  className="h-6 w-6"
                  onClick={() => setPage((p) => p + 1)}
                  disabled={page === totalPages - 1}
                >
                  <ChevronRight className="w-3 h-3" />
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
    </>
  );
}
