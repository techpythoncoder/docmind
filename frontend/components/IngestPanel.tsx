"use client";

import { useState, useRef } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  FileText,
  Link2,
  AlignLeft,
  Upload,
  CheckCircle2,
  Loader2,
  Database,
} from "lucide-react";
import { toast } from "sonner";
import { ingestFile, ingestURL, ingestText, type IngestResponse } from "@/lib/api";

interface IngestResult extends IngestResponse {
  display_name: string;
  timestamp: Date;
}

type OnSuccess = (r: IngestResponse, display_name: string) => void;

export function IngestPanel() {
  const [results, setResults] = useState<IngestResult[]>([]);

  const addResult: OnSuccess = (r, display_name) =>
    setResults((prev) => [{ ...r, display_name, timestamp: new Date() }, ...prev]);

  return (
    <div className="max-w-2xl mx-auto px-4 py-6 space-y-6">
      <div>
        <h2 className="text-base font-semibold mb-0.5">Add Documents</h2>
        <p className="text-xs text-muted-foreground">
          Upload a file, paste a URL, or type text — DocMind will process and index it so you can ask questions about it.
        </p>
      </div>

      <Tabs defaultValue="file">
        <TabsList className="w-full">
          <TabsTrigger value="file" className="flex-1 text-xs gap-1.5">
            <FileText className="w-3.5 h-3.5" /> File Upload
          </TabsTrigger>
          <TabsTrigger value="url" className="flex-1 text-xs gap-1.5">
            <Link2 className="w-3.5 h-3.5" /> URL
          </TabsTrigger>
          <TabsTrigger value="text" className="flex-1 text-xs gap-1.5">
            <AlignLeft className="w-3.5 h-3.5" /> Raw Text
          </TabsTrigger>
        </TabsList>

        <TabsContent value="file" className="mt-4">
          <FileUploadTab onSuccess={addResult} />
        </TabsContent>
        <TabsContent value="url" className="mt-4">
          <URLTab onSuccess={addResult} />
        </TabsContent>
        <TabsContent value="text" className="mt-4">
          <TextTab onSuccess={addResult} />
        </TabsContent>
      </Tabs>

      {/* Ingestion history */}
      {results.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-medium text-muted-foreground flex items-center gap-1.5">
            <Database className="w-3.5 h-3.5" /> Added this session
          </h3>
          <div className="space-y-2">
            {results.map((r, i) => (
              <div
                key={i}
                className="flex items-center justify-between px-3 py-2 rounded-lg border border-border bg-card/50 text-xs"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <CheckCircle2 className="w-3.5 h-3.5 text-green-400 shrink-0" />
                  <span className="truncate">{r.display_name}</span>
                </div>
                <div className="flex items-center gap-2 shrink-0 ml-2">
                  <Badge variant="secondary" className="text-[10px]">
                    {r.chunks_stored} sections
                  </Badge>
                  <Badge variant="outline" className="text-[10px] uppercase">
                    {r.doc_type}
                  </Badge>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function FileUploadTab({ onSuccess }: { onSuccess: OnSuccess }) {
  const [loading, setLoading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFile = async (file: File) => {
    setLoading(true);
    try {
      const result = await ingestFile(file);
      onSuccess(result, file.name);
      toast.success(`"${file.name}" saved to cloud — ${result.chunks_stored} sections ready to query`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragOver(false);
        const file = e.dataTransfer.files[0];
        if (file) handleFile(file);
      }}
      onClick={() => !loading && inputRef.current?.click()}
      className={`
        border-2 border-dashed rounded-xl p-10 text-center cursor-pointer transition-colors
        ${dragOver ? "border-primary bg-primary/5" : "border-border hover:border-primary/50 hover:bg-card/50"}
        ${loading ? "pointer-events-none opacity-60" : ""}
      `}
    >
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.docx,.doc"
        className="hidden"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) handleFile(f); }}
      />
      {loading ? (
        <Loader2 className="w-8 h-8 mx-auto mb-3 text-primary animate-spin" />
      ) : (
        <Upload className="w-8 h-8 mx-auto mb-3 text-muted-foreground" />
      )}
      <p className="text-sm font-medium mb-1">
        {loading ? "Processing…" : "Drop a file or click to browse"}
      </p>
      <p className="text-xs text-muted-foreground">Supports PDF, DOCX</p>
    </div>
  );
}

function URLTab({ onSuccess }: { onSuccess: OnSuccess }) {
  const [url, setUrl] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async () => {
    if (!url.trim()) return;
    setLoading(true);
    try {
      const result = await ingestURL(url.trim());
      const label = new URL(url.trim()).hostname;
      onSuccess(result, label);
      toast.success(`"${label}" added — ${result.chunks_stored} sections ready to query`);
      setUrl("");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "URL ingestion failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-3">
      <div>
        <label className="text-xs text-muted-foreground mb-1.5 block">Page URL</label>
        <div className="flex gap-2">
          <Input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.com/article"
            onKeyDown={(e) => e.key === "Enter" && submit()}
            disabled={loading}
            className="text-sm"
          />
          <Button onClick={submit} disabled={!url.trim() || loading} className="shrink-0">
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : "Add"}
          </Button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">
        The page content will be scraped and indexed so you can ask questions about it.
      </p>
    </div>
  );
}

function TextTab({ onSuccess }: { onSuccess: OnSuccess }) {
  const [content, setContent] = useState("");
  const [source, setSource] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async () => {
    if (!content.trim()) return;
    setLoading(true);
    try {
      const label = source.trim() || "Pasted text";
      const result = await ingestText(content.trim(), source.trim() || "raw_text");
      onSuccess(result, label);
      toast.success(`"${label}" added — ${result.chunks_stored} sections ready to query`);
      setContent("");
      setSource("");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Ingestion failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-3">
      <div>
        <label className="text-xs text-muted-foreground mb-1.5 block">Document name (optional)</label>
        <Input
          value={source}
          onChange={(e) => setSource(e.target.value)}
          placeholder="e.g. Company Handbook"
          disabled={loading}
          className="text-sm"
        />
      </div>
      <div>
        <label className="text-xs text-muted-foreground mb-1.5 block">Content</label>
        <Textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="Paste any text content here…"
          rows={8}
          disabled={loading}
          className="text-sm resize-none"
        />
      </div>
      <Button onClick={submit} disabled={!content.trim() || loading} className="w-full">
        {loading ? (
          <><Loader2 className="w-4 h-4 animate-spin mr-2" /> Processing…</>
        ) : (
          <><Upload className="w-4 h-4 mr-2" /> Add Text</>
        )}
      </Button>
    </div>
  );
}
