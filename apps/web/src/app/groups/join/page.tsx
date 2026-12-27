"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Notice, Skeleton } from "@/components/common";
import { useShop } from "@/app/providers";
import { explain } from "@/lib/shop";
import { joinGroup } from "@/lib/groups";

function JoinContent() {
  const params = useSearchParams();
  const router = useRouter();
  const { profile, error } = useShop();
  const [token, setToken] = useState("");
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");

  useEffect(() => {
    const hashToken = new URLSearchParams(window.location.hash.slice(1))
      .get("token")
      ?.trim();
    const resolved = hashToken || params.get("token")?.trim() || "";
    if (resolved) {
      window.history.replaceState(null, "", window.location.pathname);
    }
    queueMicrotask(() => {
      if (resolved) setToken(resolved);
      setReady(true);
    });
  }, [params]);

  if (!profile || !ready) {
    return (
      <main className="narrow">
        {error ? <Notice>{error}</Notice> : <Skeleton n={1} />}
      </main>
    );
  }

  async function accept() {
    setBusy(true);
    setIssue("");
    try {
      const group = await joinGroup(token);
      router.push(`/groups/${group.group_id}`);
    } catch (err) {
      setIssue(explain(err));
      setBusy(false);
    }
  }

  return (
    <main className="narrow block-card space-y-4 py-8">
      <h1 className="flex items-center gap-2 text-2xl font-extrabold">
        <Users size={24} /> Join group order
      </h1>
      {!token ? (
        <>
          <Notice>This invitation link is missing its token.</Notice>
          <Link href="/groups" className="text-link">
            Go to Group orders
          </Link>
        </>
      ) : (
        <>
          <p className="muted">
            You’re joining as <strong>{profile.name}</strong> ({profile.city}).
            Your personal diet and allergy settings will be validated when you
            add items.
          </p>
          {issue && <Notice>{issue}</Notice>}
          <div className="flex flex-wrap gap-3">
            <Button onClick={accept} disabled={busy}>
              Accept invitation &amp; join
            </Button>
            <Link href="/groups" className="text-link self-center">
              Cancel
            </Link>
          </div>
        </>
      )}
    </main>
  );
}

export default function JoinGroupPage() {
  return (
    <Suspense
      fallback={
        <main className="narrow">
          <Skeleton n={1} />
        </main>
      }
    >
      <JoinContent />
    </Suspense>
  );
}
