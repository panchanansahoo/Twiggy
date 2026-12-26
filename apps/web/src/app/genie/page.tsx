"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUp,
  Compass,
  Flame,
  Leaf,
  Menu,
  MessageCircle,
  NutOff,
  Plus,
  ReceiptText,
  Salad,
  ShoppingBag,
  Star,
  Timer,
  UserRound,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { CartPanel } from "@/components/cart";
import { Logo, Spark } from "@/components/brand";
import { Notice, Dialog, Skeleton } from "@/components/common";
import { Location } from "@/components/frame";
import { api, explain, prompts, quantity, type Profile } from "@/lib/shop";
import { approval, chat, history, type Thread, type Message } from "@/lib/chat";
import { useVoice } from "./voice";
import { ReplyCard } from "./reply";
import { useShop } from "../providers";
import "./genie.css";

function Intro({ send }: { send: (text: string) => void }) {
  return (
    <div className="intro">
      <div className="genie-mark">
        <Spark size={45} />
      </div>
      <h2>
        What sounds <em>good?</em>
      </h2>
      <p>Tell me what you’re craving or try a suggestion.</p>
      <div className="suggestions">
        {[Flame, Leaf, Timer, NutOff, Star, Salad].map((Icon, i) => (
          <button key={i} onClick={() => send(prompts[i])}>
            <Icon size={20} />
            {prompts[i]}
          </button>
        ))}
      </div>
    </div>
  );
}
function Workspace({ user }: { user: Profile }) {
  const shop = useShop();
  const db = useQueryClient();
  const threads = useQuery({
    queryKey: ["conversations", user.id],
    queryFn: () => api<Thread[]>("conversations"),
  });
  const [titles, setTitles] = useState<Record<string, string>>({});
  const [sidebar, setSidebar] = useState(false);
  const [thread, setThread] = useState<string>();
  const [entries, setEntries] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState("");
  const voice = useVoice(draft, setDraft);
  const composer = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = composer.current;
    if (!el) return;
    const observer = new ResizeObserver(() =>
      document.body.style.setProperty(
        "--genie-composer",
        el.offsetHeight + "px",
      ),
    );
    observer.observe(el);
    return () => {
      observer.disconnect();
      document.body.style.removeProperty("--genie-composer");
    };
  }, []);
  const [stream, setStream] = useState<Message>();
  const [issue, setIssue] = useState("");
  const transcript = useRef<HTMLDivElement>(null);
  const lock = useRef(false);
  const request = useRef<AbortController | null>(null);
  const initialized = useRef(false);
  const savedThread = "twiggy:chat:" + user.id;
  const [pendingId, setPendingId] = useState<string | null>(null);
  const latestOrder = entries.findLast((entry) => entry.data?.data?.order_id);
  function remember(id?: string) {
    setThread(id);
    if (id) sessionStorage.setItem(savedThread, id);
    else sessionStorage.removeItem(savedThread);
  }
  const busy = !!stream || loading;
  const last = entries.at(-1);
  const preview = entries.findLast((e) => e.data?.kind === "preview");
  const version = preview?.data?.data.cart_version;
  const stale = !!(
    approval(last) &&
    (pendingId !== last?.message_id ||
      shop.updating ||
      !shop.cart ||
      version !== shop.cart.cart_version ||
      preview?.data?.data.total_paise !== shop.cart.total_paise ||
      !shop.cart.items.length)
  );

  async function send(raw: string, fromDraft = false) {
    if (voice.recording || (fromDraft && voice.uncertain)) return;
    const speech = fromDraft && voice.spoken;
    // Keep pasted credentials out of the optimistic bubble, title and request.
    // The HTTP host independently enforces the same rule before model access.
    const message =
      /\bbearer\s+|[\w-]{40,}|(?:password|api[_ ]?key|secret|token)\s*[:=]/i.test(
        raw,
      )
        ? "[credential removed]"
        : raw.trim();
    if (!message || lock.current || shop.offline) return;
    voice.reset();
    lock.current = true;
    const incoming: Message = {
      role: "user",
      message,
      message_id: crypto.randomUUID(),
    };
    const deadline = last?.data?.data?.expires_at;
    const replyTo =
      last?.data?.kind === "usual" ||
      (approval(last) &&
        !stale &&
        deadline &&
        Date.parse(deadline) > Date.now())
        ? last?.message_id
        : undefined;
    const controller = new AbortController();
    request.current = controller;
    setPendingId(null);
    const progress: Message = {
      role: "assistant",
      message: "",
      message_id: "pending",
    };
    setDraft("");
    setIssue("");
    setEntries((old) => [...old, incoming]);
    setStream(progress);
    try {
      const { reply, tools } = await chat(
        message,
        thread,
        speech ? undefined : replyTo,
        {
          language: voice.language === "auto" ? undefined : voice.language,
          input_mode: speech ? "voice" : undefined,
          signal: controller.signal,
          start: remember,
          cart: shop.cartChanged,
          progress: (text, calls) =>
            setStream({ ...progress, message: text, tools: calls }),
        },
      );
      if (!controller.signal.aborted) voice.read(reply.message, reply.language);
      if (["preview", "second_approval"].includes(reply.kind))
        setPendingId(reply.message_id);
      if (!thread)
        setTitles((t) => ({ ...t, [reply.conversation_id]: message }));
      setEntries((old) => [
        ...old,
        {
          message_id: reply.message_id,
          message: reply.message,
          role: "assistant",
          data: reply,
          tools,
        },
      ]);
    } catch (e) {
      setIssue(
        explain(e) + " Check your cart and orders before repeating a request.",
      );
    } finally {
      request.current = null;
      setStream(undefined);
      shop.refreshCart();
      void db.invalidateQueries({ queryKey: ["conversations"] });
      lock.current = false;
    }
  }
  async function open(id?: string) {
    if (lock.current) return;
    voice.reset();
    setSidebar(false);
    setDraft("");
    setIssue("");
    if (!id) {
      setEntries([]);
      setPendingId(null);
      remember();
      return;
    }
    lock.current = true;
    setLoading(true);
    try {
      const { messages, pending_confirmation, in_progress } = await history(id);
      remember(id);
      setPendingId(pending_confirmation);
      if (in_progress)
        setIssue(
          "An earlier request may still be finishing. Reopen this conversation or check your orders.",
        );
      shop.refreshCart();
      setEntries(messages);
      if (messages[0]?.role === "user")
        setTitles((t) => ({ ...t, [id]: messages[0].message }));
    } catch (e) {
      setIssue(explain(e));
    } finally {
      setLoading(false);
      lock.current = false;
    }
  }
  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    const prompt = shop.takePrompt();
    const saved = sessionStorage.getItem(savedThread);
    if (prompt) {
      sessionStorage.removeItem(savedThread);
      queueMicrotask(() => void send(prompt));
    } else if (saved && /^[a-f0-9-]{36}$/i.test(saved))
      queueMicrotask(() => void open(saved));
  });
  useEffect(() => {
    return () => request.current?.abort();
  }, []);
  useEffect(() => {
    const box = transcript.current;
    if (!box) return;
    const answer = box.querySelector(".response:last-child");
    if (answer?.querySelector(".dish-row,.decision"))
      answer.scrollIntoView({ block: "start" });
    else box.scrollTop = box.scrollHeight;
  }, [entries, stream, loading, issue]);
  const nav = (
    <div className="chat-links">
      <Button onClick={() => open()} disabled={busy}>
        <Plus />
        New conversation
      </Button>
      <Link href="/explore">
        <Compass /> Explore restaurants
      </Link>
      <Link href="/groups">
        <Users /> Group orders
      </Link>
      <Link href="/orders">
        <ReceiptText /> My orders
      </Link>
      <h2>Recent chats</h2>
      <div className="recent">
        {threads.isPending ? (
          <p>Loading…</p>
        ) : threads.error ? (
          <Notice retry={() => void threads.refetch()}>
            History unavailable
          </Notice>
        ) : !threads.data?.length ? (
          <p>Your chats will appear here.</p>
        ) : (
          threads.data.map((t) => (
            <button
              key={t.conversation_id}
              aria-current={thread === t.conversation_id}
              disabled={busy}
              onClick={() => open(t.conversation_id)}
            >
              <MessageCircle />
              <span>
                {titles[t.conversation_id] ??
                  new Date(t.updated_at).toLocaleString("en-IN", {
                    month: "short",
                    day: "numeric",
                    hour: "numeric",
                    minute: "2-digit",
                  })}
              </span>
            </button>
          ))
        )}
      </div>
      <Link href="/profile">
        <UserRound />
        Profile
      </Link>
    </div>
  );
  const cart = (
    <CartPanel
      reviewPending={busy || voice.recording}
      review={() => {
        if (!busy) {
          shop.setDrawer(false);
          void send("Place the order");
        }
      }}
      onClose={() => shop.setDrawer(false)}
    />
  );
  const count = quantity(shop.cart);
  return (
    <main className={"genie" + (count ? " has-cart" : "")}>
      <aside className="chat-nav">
        <Logo />
        {nav}
      </aside>
      <section className="chat-main">
        <header>
          <button
            className="icon-btn show-nav"
            aria-label="Chat menu"
            onClick={() => setSidebar(true)}
          >
            <Menu size={21} />
          </button>
          <h1>
            <Spark size={24} />
            Genie
          </h1>
          <Location />
          <button
            className="icon-btn show-bag"
            onClick={() => shop.setDrawer(true)}
            aria-label={"Cart " + count + (count === 1 ? " item" : " items")}
          >
            <ShoppingBag size={20} />
            {count || ""}
          </button>
        </header>
        <div
          className="transcript"
          ref={transcript}
          role="log"
          aria-label="Conversation"
          tabIndex={0}
        >
          {loading ? (
            <Skeleton n={1} />
          ) : !entries.length ? (
            <Intro send={send} />
          ) : (
            <div className="messages">
              {entries.map((entry) => (
                <ReplyCard
                  key={entry.message_id}
                  entry={entry}
                  follow={entry === latestOrder}
                  active={
                    entry === last &&
                    !busy &&
                    !voice.recording &&
                    !issue &&
                    !shop.offline
                  }
                  stale={stale}
                  respond={send}
                />
              ))}
              {stream && (
                <ReplyCard
                  entry={stream}
                  active={false}
                  pending
                  respond={send}
                  stale={false}
                />
              )}
            </div>
          )}
          {issue && (
            <Notice>
              {issue}{" "}
              <Link href="/orders" className="text-link">
                Check orders
              </Link>
            </Notice>
          )}
        </div>
        <div className="compose" ref={composer}>
          {voice.controls(last, busy)}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void send(draft, true);
            }}
          >
            <textarea
              id="genie-message"
              name="message"
              aria-label="Message Genie"
              placeholder="Ask Genie…"
              rows={1}
              maxLength={1500}
              value={draft}
              readOnly={voice.recording}
              onChange={(e) => voice.edit(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  void send(draft, true);
                }
              }}
            />
            {!stream && voice.micButton(busy || shop.offline)}
            {stream ? (
              <button
                type="button"
                aria-label="Stop receiving response"
                onClick={() => request.current?.abort()}
              >
                ■
              </button>
            ) : (
              <button
                aria-label="Send message"
                disabled={
                  !draft.trim() ||
                  busy ||
                  shop.offline ||
                  voice.recording ||
                  voice.uncertain
                }
              >
                <ArrowUp size={22} />
              </button>
            )}
          </form>
          <p>
            {last?.data?.metrics?.mode === "rules" ? "Quick commands · " : ""}
            Simulated orders · Review ingredients before ordering.
          </p>
        </div>
      </section>
      <aside className="chat-cart">
        <h2>
          <ShoppingBag size={20} />
          Your cart
        </h2>
        {cart}
      </aside>
      {sidebar && (
        <Dialog title="Genie" onClose={() => setSidebar(false)}>
          {nav}
        </Dialog>
      )}
      {shop.drawer && (
        <Dialog title="Your cart" onClose={() => shop.setDrawer(false)}>
          {cart}
        </Dialog>
      )}
    </main>
  );
}
export default function Genie() {
  const { profile, error } = useShop();
  if (!profile)
    return (
      <main className="narrow">
        {error ? (
          <Link className="text-link" href="/login">
            Sign in
          </Link>
        ) : (
          <Skeleton n={1} />
        )}
      </main>
    );
  return <Workspace key={profile.id} user={profile} />;
}
