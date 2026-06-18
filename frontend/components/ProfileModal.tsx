"use client";

import { useState, useRef, useCallback } from "react";
import QRCode from "react-qr-code";
import { Camera, Loader2, Save, Shield, User, ShieldCheck, ShieldOff, Copy, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";
import {
  updateProfile, uploadAvatar, setup2FA, enable2FA, disable2FA, type UserProfile,
} from "@/lib/api";

interface ProfileModalProps {
  open: boolean;
  onClose: () => void;
  profile: UserProfile;
  onProfileUpdated: (p: UserProfile) => void;
}

function getInitials(profile: UserProfile): string {
  if (profile.first_name || profile.last_name) {
    return `${profile.first_name?.[0] ?? ""}${profile.last_name?.[0] ?? ""}`.toUpperCase();
  }
  return profile.username?.[0]?.toUpperCase() ?? "?";
}

const roleColor: Record<string, string> = {
  admin: "text-yellow-400 border-yellow-400/30",
  user: "text-green-400 border-green-400/30",
  viewer: "text-blue-400 border-blue-400/30",
};

export function ProfileModal({ open, onClose, profile, onProfileUpdated }: ProfileModalProps) {
  const [firstName, setFirstName] = useState(profile.first_name ?? "");
  const [lastName, setLastName] = useState(profile.last_name ?? "");
  const [username, setUsername] = useState(profile.username ?? "");
  const [avatarUrl, setAvatarUrl] = useState(profile.avatar_url);
  const [saving, setSaving] = useState(false);
  const [uploadingAvatar, setUploadingAvatar] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  // 2FA state
  const [twoFaPhase, setTwoFaPhase] = useState<"idle" | "setup_qr" | "disable">("idle");
  const [twoFaUri, setTwoFaUri] = useState<string | null>(null);
  const [twoFaSecret, setTwoFaSecret] = useState<string | null>(null);
  const [twoFaCode, setTwoFaCode] = useState("");
  const [twoFaLoading, setTwoFaLoading] = useState(false);
  const [twoFaEnabled, setTwoFaEnabled] = useState(profile.two_fa_enabled);
  const [secretCopied, setSecretCopied] = useState(false);

  const handleAvatarClick = () => fileRef.current?.click();

  const handleFileChange = useCallback(async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingAvatar(true);
    try {
      const { avatar_url } = await uploadAvatar(file);
      setAvatarUrl(avatar_url);
      onProfileUpdated({ ...profile, avatar_url });
      toast.success("Profile picture updated");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploadingAvatar(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }, [profile, onProfileUpdated]);

  const handleSave = async () => {
    setSaving(true);
    try {
      const updated = await updateProfile({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        username: username.trim(),
      });
      onProfileUpdated(updated);
      toast.success("Profile saved");
      onClose();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save profile");
    } finally {
      setSaving(false);
    }
  };

  // ── 2FA handlers ────────────────────────────────────────────────────────────

  const startSetup2FA = async () => {
    setTwoFaLoading(true);
    try {
      const { secret, otpauth_uri } = await setup2FA();
      setTwoFaSecret(secret);
      setTwoFaUri(otpauth_uri);
      setTwoFaCode("");
      setTwoFaPhase("setup_qr");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to start 2FA setup");
    } finally {
      setTwoFaLoading(false);
    }
  };

  const confirmEnable2FA = async () => {
    if (twoFaCode.length !== 6) return;
    setTwoFaLoading(true);
    try {
      await enable2FA(twoFaCode);
      setTwoFaEnabled(true);
      onProfileUpdated({ ...profile, two_fa_enabled: true });
      setTwoFaPhase("idle");
      setTwoFaCode("");
      toast.success("Two-factor authentication enabled");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Invalid code");
      setTwoFaCode("");
    } finally {
      setTwoFaLoading(false);
    }
  };

  const confirmDisable2FA = async () => {
    if (twoFaCode.length !== 6) return;
    setTwoFaLoading(true);
    try {
      await disable2FA(twoFaCode);
      setTwoFaEnabled(false);
      onProfileUpdated({ ...profile, two_fa_enabled: false });
      setTwoFaPhase("idle");
      setTwoFaCode("");
      toast.success("Two-factor authentication disabled");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Invalid code");
      setTwoFaCode("");
    } finally {
      setTwoFaLoading(false);
    }
  };

  const copySecret = () => {
    if (!twoFaSecret) return;
    navigator.clipboard.writeText(twoFaSecret);
    setSecretCopied(true);
    setTimeout(() => setSecretCopied(false), 2000);
  };

  const initials = getInitials({ ...profile, first_name: firstName || null, last_name: lastName || null });

  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) { onClose(); setTwoFaPhase("idle"); setTwoFaCode(""); } }}>
      <DialogContent className="max-w-md max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Profile</DialogTitle>
        </DialogHeader>

        {/* Avatar */}
        <div className="flex flex-col items-center gap-3 py-2">
          <div className="relative group">
            <button
              onClick={handleAvatarClick}
              disabled={uploadingAvatar}
              className="relative w-20 h-20 rounded-full overflow-hidden ring-2 ring-border focus:outline-none focus:ring-primary transition-all"
            >
              {avatarUrl ? (
                <img src={avatarUrl} alt="avatar" className="w-full h-full object-cover" />
              ) : (
                <div className="w-full h-full bg-primary/10 flex items-center justify-center">
                  <span className="text-2xl font-semibold text-primary">{initials}</span>
                </div>
              )}
              <div className="absolute inset-0 bg-black/50 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
                {uploadingAvatar
                  ? <Loader2 className="w-5 h-5 text-white animate-spin" />
                  : <Camera className="w-5 h-5 text-white" />}
              </div>
            </button>
            <input
              ref={fileRef}
              type="file"
              accept="image/jpeg,image/png,image/webp,image/gif"
              className="hidden"
              onChange={handleFileChange}
            />
          </div>
          <p className="text-xs text-muted-foreground">Click to upload · JPEG, PNG, WebP · max 5 MB</p>
        </div>

        {/* Form */}
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <label className="text-xs text-muted-foreground">First name</label>
              <Input value={firstName} onChange={(e) => setFirstName(e.target.value)} placeholder="First name" disabled={saving} />
            </div>
            <div className="space-y-1">
              <label className="text-xs text-muted-foreground">Last name</label>
              <Input value={lastName} onChange={(e) => setLastName(e.target.value)} placeholder="Last name" disabled={saving} />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">Username</label>
            <Input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Username" disabled={saving} />
          </div>

          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">Email</label>
            <Input value={profile.email ?? "—"} disabled className="opacity-60" />
          </div>

          <div className="flex items-center gap-2 pt-1">
            <span className="text-xs text-muted-foreground">Role</span>
            <Badge variant="outline" className={`text-xs gap-1 ${roleColor[profile.role] ?? ""}`}>
              {profile.role === "admin" ? <Shield className="w-3 h-3" /> : <User className="w-3 h-3" />}
              {profile.role}
            </Badge>
          </div>
        </div>

        {/* ── 2FA Section ── */}
        <div className="border border-border rounded-lg p-4 space-y-3 mt-1">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-muted-foreground" />
              <span className="text-sm font-medium">Two-factor authentication</span>
            </div>
            <Badge
              variant="outline"
              className={twoFaEnabled
                ? "text-green-400 border-green-400/30 text-xs"
                : "text-muted-foreground text-xs"}
            >
              {twoFaEnabled ? "Enabled" : "Disabled"}
            </Badge>
          </div>

          {/* Idle — show enable/disable button */}
          {twoFaPhase === "idle" && (
            <>
              {!twoFaEnabled ? (
                <div className="space-y-2">
                  <p className="text-xs text-muted-foreground">
                    Add an extra layer of security. You will need your authenticator app (Google Authenticator, Authy, etc.) every time you log in.
                  </p>
                  <Button
                    variant="outline"
                    size="sm"
                    className="w-full gap-1.5 text-xs"
                    onClick={startSetup2FA}
                    disabled={twoFaLoading}
                  >
                    {twoFaLoading
                      ? <Loader2 className="w-3 h-3 animate-spin" />
                      : <ShieldCheck className="w-3 h-3" />}
                    Enable 2FA
                  </Button>
                </div>
              ) : (
                <div className="space-y-2">
                  <p className="text-xs text-muted-foreground">
                    2FA is active. Your account requires an authenticator code on every login.
                  </p>
                  <Button
                    variant="outline"
                    size="sm"
                    className="w-full gap-1.5 text-xs text-destructive hover:text-destructive"
                    onClick={() => { setTwoFaCode(""); setTwoFaPhase("disable"); }}
                  >
                    <ShieldOff className="w-3 h-3" /> Disable 2FA
                  </Button>
                </div>
              )}
            </>
          )}

          {/* Setup — QR code + verify step */}
          {twoFaPhase === "setup_qr" && twoFaUri && (
            <div className="space-y-4">
              <p className="text-xs text-muted-foreground">
                Scan this QR code with your authenticator app, then enter the 6-digit code to confirm.
              </p>
              <div className="flex justify-center p-3 bg-white rounded-lg">
                <QRCode value={twoFaUri} size={160} />
              </div>
              {twoFaSecret && (
                <div className="space-y-1">
                  <p className="text-xs text-muted-foreground">Can&apos;t scan? Enter this key manually:</p>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 text-xs font-mono bg-muted px-2 py-1.5 rounded tracking-widest truncate">
                      {twoFaSecret}
                    </code>
                    <button
                      onClick={copySecret}
                      className="shrink-0 p-1.5 rounded hover:bg-muted transition-colors"
                      title="Copy key"
                    >
                      {secretCopied
                        ? <Check className="w-3.5 h-3.5 text-green-400" />
                        : <Copy className="w-3.5 h-3.5 text-muted-foreground" />}
                    </button>
                  </div>
                </div>
              )}
              <div className="space-y-2">
                <Input
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  maxLength={6}
                  placeholder="Enter 6-digit code"
                  value={twoFaCode}
                  onChange={(e) => setTwoFaCode(e.target.value.replace(/\D/g, ""))}
                  onKeyDown={(e) => { if (e.key === "Enter") confirmEnable2FA(); }}
                  className="text-center font-mono tracking-widest text-lg h-11"
                  autoFocus
                  disabled={twoFaLoading}
                />
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    className="flex-1 text-xs"
                    onClick={() => { setTwoFaPhase("idle"); setTwoFaCode(""); }}
                    disabled={twoFaLoading}
                  >
                    Cancel
                  </Button>
                  <Button
                    size="sm"
                    className="flex-1 text-xs gap-1.5"
                    onClick={confirmEnable2FA}
                    disabled={twoFaCode.length !== 6 || twoFaLoading}
                  >
                    {twoFaLoading ? <Loader2 className="w-3 h-3 animate-spin" /> : <ShieldCheck className="w-3 h-3" />}
                    Verify &amp; Enable
                  </Button>
                </div>
              </div>
            </div>
          )}

          {/* Disable — verify code then remove 2FA */}
          {twoFaPhase === "disable" && (
            <div className="space-y-3">
              <p className="text-xs text-muted-foreground">
                Enter your current authenticator code to confirm disabling 2FA.
              </p>
              <Input
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                maxLength={6}
                placeholder="Enter 6-digit code"
                value={twoFaCode}
                onChange={(e) => setTwoFaCode(e.target.value.replace(/\D/g, ""))}
                onKeyDown={(e) => { if (e.key === "Enter") confirmDisable2FA(); }}
                className="text-center font-mono tracking-widest text-lg h-11"
                autoFocus
                disabled={twoFaLoading}
              />
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  className="flex-1 text-xs"
                  onClick={() => { setTwoFaPhase("idle"); setTwoFaCode(""); }}
                  disabled={twoFaLoading}
                >
                  Cancel
                </Button>
                <Button
                  variant="destructive"
                  size="sm"
                  className="flex-1 text-xs gap-1.5"
                  onClick={confirmDisable2FA}
                  disabled={twoFaCode.length !== 6 || twoFaLoading}
                >
                  {twoFaLoading ? <Loader2 className="w-3 h-3 animate-spin" /> : <ShieldOff className="w-3 h-3" />}
                  Disable 2FA
                </Button>
              </div>
            </div>
          )}
        </div>

        <DialogFooter className="mt-2">
          <Button variant="outline" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button onClick={handleSave} disabled={saving || !username.trim()} className="gap-1.5">
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
            Save changes
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
