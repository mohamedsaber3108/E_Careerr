import { useCallback, useEffect, useState } from "react";
import { Loader2, Puzzle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/services/client";
import { askExtension, extensionInstalled } from "@/lib/extension-bridge";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

interface ExtKey {
  id: number;
  name: string;
  is_active: boolean;
  last_used_at: string | null;
}

/**
 * Settings card: connect the browser extension with one click (a 60 second one-time code, passed to the extension
 * by the site bridge) and revoke it. Connected means the server has an active key AND this browser's extension holds it.
 */
export function ExtensionConnectCard({ isAr }: { isAr: boolean }) {
  const d = (isAr ? ar : en).extensionConnect as Record<string, string>;
  const [keys, setKeys] = useState<ExtKey[]>([]);
  const [local, setLocal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const installed = extensionInstalled();

  const refresh = useCallback(async () => {
    try {
      const res = await apiRequest<ExtKey[] | { data?: ExtKey[] }>("/auth/extension-tokens/");
      setKeys(Array.isArray(res) ? res : res?.data ?? []);
    } catch {
      setKeys([]);
    }
    if (extensionInstalled()) setLocal((await askExtension("ecareer:status")).connected);
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const active = keys.filter((k) => k.is_active);
  const connected = active.length > 0 && local;

  const connect = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const res = await apiRequest<{ code: string }>("/auth/extension-connect/code/", { method: "POST" });
      const result = await askExtension("ecareer:connect", { code: res.code });
      if (!result.ok) throw new Error("connect_failed");
      await refresh();
    } catch {
      setMessage({ kind: "error", text: d.failed });
    } finally {
      setBusy(false);
    }
  };

  const revoke = async () => {
    setBusy(true);
    setMessage(null);
    try {
      for (const k of active) await apiRequest(`/auth/extension-tokens/${k.id}/revoke/`, { method: "DELETE" });
      if (installed) await askExtension("ecareer:disconnect");
      setMessage({ kind: "ok", text: d.revoked });
      await refresh();
    } catch {
      setMessage({ kind: "error", text: d.failed });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card data-testid="extension-connect">
      <CardHeader>
        <div className="flex items-center gap-2">
          <Puzzle className="h-5 w-5 text-primary" aria-hidden />
          <CardTitle>{d.title}</CardTitle>
        </div>
        <CardDescription>{d.desc}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <p role="status" data-testid="extension-state" className={connected ? "font-medium text-success" : "text-muted-foreground"}>
          {connected ? d.connected : d.disconnected}
        </p>
        {!installed && <p className="text-sm text-muted-foreground">{d.notInstalled}</p>}
        <div className="flex flex-wrap gap-2">
          <Button onClick={connect} disabled={busy || !installed}>
            {busy && <Loader2 className="me-2 h-4 w-4 animate-spin" aria-hidden />}
            {busy ? d.connecting : connected || active.length > 0 ? d.reconnect : d.connect}
          </Button>
          {active.length > 0 && (
            <Button variant="outline" onClick={revoke} disabled={busy}>{d.revoke}</Button>
          )}
        </div>
        {message && (
          <p role={message.kind === "error" ? "alert" : "status"} className={message.kind === "error" ? "text-sm text-destructive" : "text-sm"}>
            {message.text}
          </p>
        )}
        <p className="text-xs text-muted-foreground">{d.hint}</p>
        <p className="text-xs text-muted-foreground">{d.fallback}</p>
      </CardContent>
    </Card>
  );
}
