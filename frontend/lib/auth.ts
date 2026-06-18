const STORAGE_KEY = "docmind_auth";

export interface AuthUser {
  token: string;
  user_id: string;
  username: string;
  email: string | null;
  role: "admin" | "user" | "viewer";
}

export function getAuth(): AuthUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as AuthUser) : null;
  } catch {
    return null;
  }
}

export function setAuth(user: AuthUser): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(user));
}

export function clearAuth(): void {
  localStorage.removeItem(STORAGE_KEY);
}

export function isAdmin(user: AuthUser | null): boolean {
  return user?.role === "admin";
}

export function canIngest(user: AuthUser | null): boolean {
  return user?.role === "admin" || user?.role === "user";
}
