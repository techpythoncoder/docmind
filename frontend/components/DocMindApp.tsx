"use client";

import { useState, useEffect, useRef, useCallback } from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  MessageSquare, Upload, Brain, Wifi, WifiOff, LogOut,
  Shield, User, Files, SquarePen, Trash2, Loader2,
} from "lucide-react";
import { toast } from "sonner";
import { ChatPanel } from "@/components/ChatPanel";
import { IngestPanel } from "@/components/IngestPanel";
import { DocumentsPanel } from "@/components/DocumentsPanel";
import { LoginPage } from "@/components/LoginPage";
import { ProfileModal } from "@/components/ProfileModal";
import { getAuth, setAuth, clearAuth, canIngest, type AuthUser } from "@/lib/auth";
import { healthCheck, getSessions, deleteSession, getMe, getMeWithToken, type ChatSession, type UserProfile } from "@/lib/api";

export function DocMindApp() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [online, setOnline] = useState<boolean | null>(null);

  // Profile (fetched from server — includes avatar URL + full name)
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [profileOpen, setProfileOpen] = useState(false);

  // Resizable sidebar
  const [sidebarWidth, setSidebarWidth] = useState(192);
  const isResizing = useRef(false);

  const startResize = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    isResizing.current = true;
    const onMove = (ev: MouseEvent) => {
      if (!isResizing.current) return;
      setSidebarWidth(Math.min(Math.max(ev.clientX, 140), 360));
    };
    const onUp = () => {
      isResizing.current = false;
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
    };
    document.addEventListener("mousemove", onMove);
    document.addEventListener("mouseup", onUp);
  }, []);

  // Session state lives here — sidebar is part of the app shell, not ChatPanel
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>(() => crypto.randomUUID());
  const [sessionsLoading, setSessionsLoading] = useState(true);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const oauthToken = params.get("token");
    if (oauthToken) {
      // Remove token from URL immediately so it's not visible / bookmarked
      window.history.replaceState({}, "", window.location.pathname);
      getMeWithToken(oauthToken)
        .then((p) => {
          const authUser = {
            token: oauthToken,
            user_id: p.user_id,
            username: p.username,
            email: p.email,
            role: p.role as "admin" | "user" | "viewer",
          };
          setAuth(authUser);
          setUser(authUser);
          setProfile(p);
        })
        .catch(() => {})
        .finally(() => setHydrated(true));
    } else {
      setUser(getAuth());
      setHydrated(true);
    }
  }, []);

  useEffect(() => {
    healthCheck().then(setOnline);
    const id = setInterval(() => healthCheck().then(setOnline), 15000);
    return () => clearInterval(id);
  }, []);

  // Fetch full profile (avatar URL, names) on login / user switch
  useEffect(() => {
    if (!user) { setProfile(null); return; }
    getMe().then(setProfile).catch(() => {});
  }, [user?.user_id]);

  useEffect(() => {
    if (!user) return;
    setSessionsLoading(true);
    getSessions()
      .then((s) => {
        setSessions(s);
        if (s.length > 0) setActiveSessionId(s[0].id);
      })
      .catch(() => {})
      .finally(() => setSessionsLoading(false));
  }, [user?.user_id]);

  const logout = () => {
    clearAuth();
    setUser(null);
    setSessions([]);
    setActiveSessionId(crypto.randomUUID());
    toast.success("Logged out");
  };

  const startNewChat = () => setActiveSessionId(crypto.randomUUID());

  const switchSession = (id: string) => {
    if (id !== activeSessionId) setActiveSessionId(id);
  };

  const removeSession = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    try {
      await deleteSession(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
      if (id === activeSessionId) startNewChat();
    } catch {
      toast.error("Failed to delete session");
    }
  };

  const handleSessionCreated = (id: string, title: string) => {
    setSessions((prev) => {
      if (prev.some((s) => s.id === id)) return prev;
      return [{ id, title, created_at: new Date().toISOString() }, ...prev];
    });
  };

  if (!hydrated) return null;
  if (!user) return <LoginPage onLogin={setUser} />;

  const roleIcon = user.role === "admin" ? <Shield className="w-3 h-3" /> : <User className="w-3 h-3" />;
  const roleColor = user.role === "admin"
    ? "text-yellow-400 border-yellow-400/30"
    : user.role === "viewer"
    ? "text-blue-400 border-blue-400/30"
    : "text-green-400 border-green-400/30";

  const displayName = profile
    ? [profile.first_name, profile.last_name].filter(Boolean).join(" ") || profile.username
    : user.username;

  const initials = profile
    ? ((profile.first_name?.[0] ?? "") + (profile.last_name?.[0] ?? "")).toUpperCase() || profile.username[0].toUpperCase()
    : user.username[0].toUpperCase();

  const isKnownSession = sessions.some((s) => s.id === activeSessionId);

  return (
    <div className="fixed inset-0 flex flex-col bg-background">

      {/* ── Header ── */}
      <header className="border-b border-border px-6 py-3 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-primary">
            <Brain className="w-4 h-4 text-primary-foreground" />
          </div>
          <div>
            <h1 className="text-sm font-semibold">DocMind</h1>
            <p className="text-xs text-muted-foreground">RAG Document Intelligence</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {online === null ? null : online ? (
            <Badge variant="outline" className="text-xs gap-1.5 text-green-400 border-green-400/30">
              <Wifi className="w-3 h-3" /> API Online
            </Badge>
          ) : (
            <Badge variant="outline" className="text-xs gap-1.5 text-red-400 border-red-400/30">
              <WifiOff className="w-3 h-3" /> API Offline
            </Badge>
          )}
          {/* Clickable avatar + name — opens profile modal */}
          <button
            onClick={() => setProfileOpen(true)}
            className="flex items-center gap-2 rounded-md px-2 py-1 hover:bg-muted/50 transition-colors"
            title="Edit profile"
          >
            <div className="w-6 h-6 rounded-full overflow-hidden ring-1 ring-border shrink-0">
              {profile?.avatar_url ? (
                <img src={profile.avatar_url} alt="avatar" className="w-full h-full object-cover" />
              ) : (
                <div className="w-full h-full bg-primary/10 flex items-center justify-center">
                  <span className="text-[10px] font-semibold text-primary leading-none">{initials}</span>
                </div>
              )}
            </div>
            <span className="text-xs font-medium hidden sm:block max-w-[120px] truncate">{displayName}</span>
            <Badge variant="outline" className={`text-xs gap-1 ${roleColor}`}>
              {roleIcon} {user.role}
            </Badge>
          </button>
          <Button variant="ghost" size="icon" className="h-7 w-7" onClick={logout} title="Logout">
            <LogOut className="w-3.5 h-3.5" />
          </Button>
        </div>
      </header>

      {/* ── Body: sidebar + tabs side by side ── */}
      <div className="flex-1 min-h-0 flex overflow-hidden">

        {/* Sessions sidebar — resizable via drag handle on right edge */}
        <div className="shrink-0 border-r border-border flex flex-col bg-muted/20 relative" style={{ width: sidebarWidth }}>
          {/* New Chat button — same row height as the tab bar below */}
          <div className="px-3 py-3 border-b border-border shrink-0">
            <Button
              variant="outline"
              size="sm"
              className="w-full gap-1.5 text-xs h-8"
              onClick={startNewChat}
            >
              <SquarePen className="w-3 h-3" /> New Chat
            </Button>
          </div>

          <ScrollArea className="flex-1">
            {sessionsLoading ? (
              <div className="flex justify-center py-8">
                <Loader2 className="w-4 h-4 animate-spin text-muted-foreground" />
              </div>
            ) : sessions.length === 0 ? (
              <p className="text-[10px] text-muted-foreground text-center px-3 py-6">
                No conversations yet
              </p>
            ) : (
              <div className="py-1">
                {sessions.map((s) => (
                  <div
                    key={s.id}
                    onClick={() => switchSession(s.id)}
                    className={`group flex items-center gap-1.5 px-3 py-2 cursor-pointer text-xs transition-colors ${
                      s.id === activeSessionId
                        ? "bg-accent text-accent-foreground"
                        : "hover:bg-muted/50 text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <MessageSquare className="w-3 h-3 shrink-0 opacity-60" />
                    <span className="flex-1 truncate leading-snug">{s.title}</span>
                    <button
                      onClick={(e) => removeSession(e, s.id)}
                      title="Delete chat"
                      className="shrink-0 opacity-30 hover:opacity-100 hover:text-destructive transition-all"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </ScrollArea>

          {/* Drag handle — grab to resize sidebar width */}
          <div
            onMouseDown={startResize}
            className="absolute right-0 top-0 h-full w-1 cursor-col-resize hover:bg-primary/40 transition-colors z-10"
            title="Drag to resize"
          />
        </div>

        {/* Tabs: bar + content — occupies everything to the right of the sidebar */}
        <Tabs defaultValue="chat" className="flex-1 min-h-0 flex flex-col overflow-hidden">
          <div className="px-4 pt-3 border-b border-border shrink-0">
            <TabsList className="h-8">
              <TabsTrigger value="chat" className="text-xs gap-1.5">
                <MessageSquare className="w-3.5 h-3.5" /> Chat
              </TabsTrigger>
              {canIngest(user) && (
                <TabsTrigger value="ingest" className="text-xs gap-1.5">
                  <Upload className="w-3.5 h-3.5" /> Add Documents
                </TabsTrigger>
              )}
              <TabsTrigger value="documents" className="text-xs gap-1.5">
                <Files className="w-3.5 h-3.5" />
                {user.role === "admin" ? "All Documents" : "My Documents"}
              </TabsTrigger>
            </TabsList>
          </div>

          <TabsContent
            value="chat"
            forceMount
            className="flex-1 min-h-0 mt-0 flex flex-col overflow-hidden data-[state=inactive]:hidden"
          >
            <ChatPanel
              sessionId={activeSessionId}
              isKnownSession={isKnownSession}
              onSessionCreated={handleSessionCreated}
            />
          </TabsContent>
          {canIngest(user) && (
            <TabsContent value="ingest" className="flex-1 min-h-0 mt-0 overflow-y-auto">
              <IngestPanel />
            </TabsContent>
          )}
          <TabsContent value="documents" className="flex-1 min-h-0 mt-0 overflow-y-auto">
            <DocumentsPanel user={user} />
          </TabsContent>
        </Tabs>

      </div>

      {/* Profile modal — only mount when we have a profile to edit */}
      {profile && (
        <ProfileModal
          open={profileOpen}
          onClose={() => setProfileOpen(false)}
          profile={profile}
          onProfileUpdated={setProfile}
        />
      )}
    </div>
  );
}
