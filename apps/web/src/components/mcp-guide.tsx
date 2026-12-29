"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Cable,
  CheckCircle2,
  Eye,
  LockKeyhole,
  PencilLine,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { apiBase } from "@/lib/api";
import { CopyButton, Notice } from "./common";
import { buttonVariants } from "./ui/button";

type Category = "all" | "discovery" | "cart" | "history" | "memory" | "orders";
type Access = "read" | "write" | "private";
type SessionTab = "json" | "curl" | "powershell";

type ToolEntry = {
  name: string;
  category: Exclude<Category, "all">;
  access: Access;
  summary: string;
};

const TOOLS: ToolEntry[] = [
  {
    name: "search_restaurants",
    category: "discovery",
    access: "read",
    summary: "Find restaurants and matching dishes in your city. Names are untrusted data.",
  },
  {
    name: "get_menu",
    category: "discovery",
    access: "read",
    summary: "List compatible dishes by restaurant ID. Check availability before adding.",
  },
  {
    name: "view_cart",
    category: "cart",
    access: "read",
    summary: "Read current lines, item IDs, version, restrictions, totals, ETA, and warnings.",
  },
  {
    name: "add_to_cart",
    category: "cart",
    access: "write",
    summary: "Add or increment a dish. Order budget is a hard rupee cap; limits only tighten.",
  },
  {
    name: "update_cart_item",
    category: "cart",
    access: "write",
    summary: "Set an existing cart item ID to an absolute positive quantity.",
  },
  {
    name: "replace_cart_item",
    category: "cart",
    access: "write",
    summary: "Replace an item at the same restaurant. Omit quantity to keep the current count.",
  },
  {
    name: "remove_from_cart",
    category: "cart",
    access: "write",
    summary: "Remove a line by its cart item ID.",
  },
  {
    name: "clear_cart",
    category: "cart",
    access: "write",
    summary: "Remove all lines after user approval. Current order restrictions remain.",
  },
  {
    name: "get_order_history",
    category: "history",
    access: "read",
    summary: "Read past orders and historical price snapshots. Recheck before reordering.",
  },
  {
    name: "get_preferences",
    category: "history",
    access: "read",
    summary: "Read saved choices and delivery patterns by meal. Recheck safety before ordering.",
  },
  {
    name: "get_usual_order",
    category: "history",
    access: "read",
    summary: "Quote a currently eligible usual or latest delivered meal without editing the cart.",
  },
  {
    name: "add_usual_to_cart",
    category: "history",
    access: "private",
    summary: "After separate consent, add a freshly revalidated meal to an empty cart.",
  },
  {
    name: "recall_memories",
    category: "memory",
    access: "read",
    summary: "Read owner-scoped soft preference notes and sanitized recent thread summaries.",
  },
  {
    name: "remember_memory",
    category: "memory",
    access: "write",
    summary: "Save a non-safety soft preference note. Rejects diet, allergen, and budget terms.",
  },
  {
    name: "forget_memory",
    category: "memory",
    access: "write",
    summary: "Delete a matching soft preference note for the authenticated owner.",
  },
  {
    name: "get_conversation_summaries",
    category: "memory",
    access: "read",
    summary: "Read recent sanitized conversation summaries for cross-thread continuity.",
  },
  {
    name: "clear_all_memories",
    category: "memory",
    access: "private",
    summary: "Wipe all soft memories, thread summaries, and reset inference.",
  },
  {
    name: "apply_profile_preference",
    category: "memory",
    access: "private",
    summary: "Apply a confirmed permanent Profile safety update.",
  },
  {
    name: "preview_order",
    category: "orders",
    access: "private",
    summary: "Review the cart and keep the expiring confirmation ID private.",
  },
  {
    name: "place_order",
    category: "orders",
    access: "private",
    summary: "Submit one explicit decision. Above ₹2,000 requires a second approval with challenge.",
  },
  {
    name: "track_order",
    category: "orders",
    access: "read",
    summary: "Track an owned order by UUID, including status, original ETA, and history.",
  },
  {
    name: "cancel_order",
    category: "orders",
    access: "write",
    summary: "Cancel an owned order before preparation starts, after user approval.",
  },
];

const CATEGORIES: { id: Category; label: string }[] = [
  { id: "all", label: "All" },
  { id: "discovery", label: "Discovery" },
  { id: "cart", label: "Cart" },
  { id: "history", label: "History" },
  { id: "memory", label: "Memory" },
  { id: "orders", label: "Orders" },
];

const ERRORS: { code: string; meaning: string }[] = [
  { code: "401", meaning: "Bearer token is missing, invalid, expired, or revoked." },
  { code: "403", meaning: "Origin header is disallowed or repeated." },
  { code: "421", meaning: "Host header is not in MCP_ALLOWED_HOSTS." },
  { code: "429", meaning: "Caller hit the per-minute rate limit." },
  { code: "DIET_VIOLATION", meaning: "Dish does not match the diner's diet limit." },
  { code: "ALLERGEN_CONFLICT", meaning: "Dish contains or cannot clear a declared allergen." },
  { code: "BUDGET_EXCEEDED", meaning: "Item or cart total exceeds the active rupee cap. Re-read view_cart if order_budget tightened." },
  { code: "CART_VERSION_CONFLICT", meaning: "Stale expected_version — re-read view_cart first." },
  { code: "CONFIRMATION_STALE", meaning: "Confirmation was already declined, consumed, or invalidated — request a fresh preview_order." },
  { code: "INVALID_CONFIRMATION", meaning: "Missing, expired, reused, or mismatched approval." },
  { code: "NOT_FOUND", meaning: "Resource does not exist or belongs to another owner." },
];

function AccessBadge({ access }: { access: Access }) {
  if (access === "read") {
    return (
      <span className="mcp-badge mcp-badge-read">
        <Eye size={11} aria-hidden />
        Read
      </span>
    );
  }
  if (access === "private") {
    return (
      <span className="mcp-badge mcp-badge-private">
        <LockKeyhole size={11} aria-hidden />
        Trusted UI
      </span>
    );
  }
  return (
    <span className="mcp-badge mcp-badge-write">
      <PencilLine size={11} aria-hidden />
      Write
    </span>
  );
}

export function McpGuide() {
  const [sessionTab, setSessionTab] = useState<SessionTab>("json");
  const [category, setCategory] = useState<Category>("all");

  const tokenUrl = `${apiBase}/api/eval/token`;
  const mcpUrl = `${apiBase}/mcp`;
  const tokenPayload = JSON.stringify(
    {
      city: "Bengaluru",
      diet: "veg",
      allergens: ["peanut"],
      budget: 500,
    },
    null,
    2,
  );
  const compactPayload = JSON.stringify({
    city: "Bengaluru",
    diet: "veg",
    allergens: ["peanut"],
    budget: 500,
  });
  const curlCmd = `(
  set -eu
  base='${apiBase}'
  body='${compactPayload}'
  token=$(curl -fsS "$base/api/eval/token" -H 'Content-Type: application/json' -d "$body" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
  trap 'curl -fsS -X POST "$base/api/auth/logout" -H "Authorization: Bearer $token" >/dev/null' EXIT
  npx --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/list --header "Authorization: Bearer $token"
)`;
  const psCmd = `$base = '${apiBase}'
$body = '${compactPayload}'
$token = (Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body).token
try {
    npx.cmd --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base/mcp" --transport http --method tools/list --header "Authorization: Bearer $token"
} finally {
    Invoke-RestMethod -Method Post -Uri "$base/api/auth/logout" -Headers @{ Authorization = "Bearer $token" } | Out-Null
    Remove-Variable token
}`;
  const inspectorCmd = `npx @modelcontextprotocol/inspector@2.20.0 --server-url ${mcpUrl} --transport http`;
  const cursorConfig = JSON.stringify(
    {
      mcpServers: {
        "twiggy-genie": {
          url: mcpUrl,
          headers: {
            Authorization: "Bearer <token>",
          },
        },
      },
    },
    null,
    2,
  );

  const sessionSnippets: Record<SessionTab, { label: string; copyLabel: string; value: string }> = {
    json: { label: "Payload JSON", copyLabel: "Copy JSON", value: tokenPayload },
    curl: { label: "Bash / curl", copyLabel: "Copy bash", value: curlCmd },
    powershell: { label: "PowerShell", copyLabel: "Copy PS", value: psCmd },
  };
  const activeSnippet = sessionSnippets[sessionTab];
  const visibleTools =
    category === "all" ? TOOLS : TOOLS.filter((t) => t.category === category);

  return (
    <main className="guide mcp-page wrap">
      <section className="block-card mcp-hero">
        <div className="mcp-hero-top">
          <div className="brand-icon">
            <Cable size={26} aria-hidden />
          </div>
          <div className="mcp-hero-copy">
            <span className="section-eyebrow">Developer Guide</span>
            <h1>Connect to Twiggy</h1>
            <p className="muted mcp-lead">
              Connect any Streamable HTTP MCP client directly to the Commerce
              API. All orders are simulated and isolated to your bearer token.
            </p>
          </div>
        </div>

        <div className="mcp-pills" aria-label="Server capabilities">
          <span className="mcp-pill tabular-nums">
            <CheckCircle2 size={13} aria-hidden />
            {TOOLS.length} MCP tools
          </span>
          <span className="mcp-pill">
            <Terminal size={13} aria-hidden />
            Streamable HTTP
          </span>
          <span className="mcp-pill">
            <LockKeyhole size={13} aria-hidden />
            Bearer auth
          </span>
          <span className="mcp-pill">
            <ShieldCheck size={13} aria-hidden />
            Fail-closed guardrails
          </span>
        </div>

        <div className="mcp-endpoints">
          <div className="mcp-endpoint-card">
            <div className="mcp-endpoint-head">
              <span className="mcp-endpoint-label">Token endpoint</span>
              <CopyButton value={tokenUrl} label="Copy URL" className="mcp-inline-copy" />
            </div>
            <pre aria-label="Token endpoint">POST {tokenUrl}</pre>
            <p className="fine">
              Send <code>Content-Type: application/json</code>. Each request
              creates a fresh guest owner with an empty cart.
            </p>
          </div>
          <div className="mcp-endpoint-card">
            <div className="mcp-endpoint-head">
              <span className="mcp-endpoint-label">MCP endpoint</span>
              <CopyButton value={mcpUrl} label="Copy URL" className="mcp-inline-copy" />
            </div>
            <pre aria-label="MCP endpoint">{mcpUrl}</pre>
            <p className="fine">
              Use this exact path with no trailing slash or query string. Pass{" "}
              <code>Authorization: Bearer &lt;token&gt;</code> on every call.
            </p>
          </div>
        </div>

        <div className="mcp-cta-row">
          <Link href="/genie" className={buttonVariants()}>
            Ask Genie <ArrowRight size={15} aria-hidden />
          </Link>
          <Link href="/trust" className={buttonVariants({ variant: "outline" })}>
            Safety lab
          </Link>
          <Link href="/status" className={buttonVariants({ variant: "outline" })}>
            Service status
          </Link>
        </div>
      </section>

      <section className="block-card mcp-step">
        <div className="mcp-step-head">
          <span className="mcp-step-num" aria-hidden>
            1
          </span>
          <div>
            <h2>Get a private session</h2>
            <p className="muted">
              Issue a disposable evaluation token or run the CLI snippets below
              to list tools and automatically log out afterward.
            </p>
          </div>
        </div>

        <div className="mcp-tabs" role="group" aria-label="Session snippet format">
          {(["json", "curl", "powershell"] as const).map((id) => (
            <button
              key={id}
              type="button"
              className="mcp-tab"
              aria-pressed={sessionTab === id}
              onClick={() => setSessionTab(id)}
            >
              {sessionSnippets[id].label}
            </button>
          ))}
        </div>

        <div className="code-block">
          <pre>{activeSnippet.value}</pre>
          <CopyButton
            value={activeSnippet.value}
            label={activeSnippet.copyLabel}
            className="code-copy"
          />
        </div>
        <p className="fine">
          Revoke sessions when done with{" "}
          <code>POST {apiBase}/api/auth/logout</code> using the same bearer
          header. Keep credentials out of chats, URLs, and committed configs.
        </p>
      </section>

      <section className="block-card mcp-step">
        <div className="mcp-step-head">
          <span className="mcp-step-num" aria-hidden>
            2
          </span>
          <div>
            <h2>Connect your client</h2>
            <p className="muted">
              Launch the interactive MCP Inspector locally or add the Streamable
              HTTP server config to your MCP client.
            </p>
          </div>
        </div>

        <div className="mcp-subblock">
          <h3 className="mcp-subheading">Interactive MCP Inspector</h3>
          <div className="code-block">
            <pre>{inspectorCmd}</pre>
            <CopyButton value={inspectorCmd} label="Copy cmd" className="code-copy" />
          </div>
        </div>

        <div className="mcp-subblock">
          <h3 className="mcp-subheading">
            Cursor / <code>mcp.json</code> template
          </h3>
          <div className="code-block">
            <pre>{cursorConfig}</pre>
            <CopyButton value={cursorConfig} label="Copy JSON" className="code-copy" />
          </div>
          <p className="fine">
            Verified with official Python MCP SDK 1.30.0 and Inspector CLI
            2.20.0. Cursor, Claude Desktop, and the graphical Inspector remain
            unverified.
          </p>
        </div>
      </section>

      <section className="block-card mcp-step">
        <div className="mcp-step-head">
          <span className="mcp-step-num" aria-hidden>
            3
          </span>
          <div>
            <h2>Tool catalog ({TOOLS.length} tools)</h2>
            <p className="muted">
              Filter by area. <strong>Trusted UI</strong> tools must stay behind
              a host-mediated approval interface, never called blindly by a
              model.
            </p>
          </div>
        </div>

        <div className="mcp-tabs" role="group" aria-label="Filter tools by category">
          {CATEGORIES.map(({ id, label }) => {
            const count =
              id === "all"
                ? TOOLS.length
                : TOOLS.filter((t) => t.category === id).length;
            return (
              <button
                key={id}
                type="button"
                className="mcp-tab"
                aria-pressed={category === id}
                onClick={() => setCategory(id)}
              >
                {label} <span className="tabular-nums">({count})</span>
              </button>
            );
          })}
        </div>

        <ul className="mcp-tool-list" role="list">
          {visibleTools.map((t) => (
            <li className="mcp-tool-card" key={t.name}>
              <div className="mcp-tool-top">
                <code className="mcp-tool-name">{t.name}</code>
                <AccessBadge access={t.access} />
              </div>
              <p className="mcp-tool-summary">{t.summary}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="block-card mcp-step">
        <div className="mcp-step-head">
          <span className="mcp-step-num" aria-hidden>
            4
          </span>
          <div>
            <h2>Trusted checkout &amp; error codes</h2>
            <p className="muted">
              Every placement revalidates diet, allergens, budget, and IST
              opening hours inside Commerce.
            </p>
          </div>
        </div>

        <ol className="mcp-flow" aria-label="Checkout approval flow">
          <li>
            <strong>1. Preview</strong>
            <span>
              Call <code>preview_order</code> and show items, fees, ETA, and
              warnings. Keep <code>confirmation_id</code> private.
            </span>
          </li>
          <li>
            <strong>2. Approve or decline</strong>
            <span>
              After explicit user input, call <code>place_order</code> with{" "}
              <code>approve</code> or <code>decline</code>.
            </span>
          </li>
          <li>
            <strong>3. Above ₹2,000</strong>
            <span>
              Submit a separate second decision with a new{" "}
              <code>idempotency_key</code>, the returned{" "}
              <code>challenge_id</code>, and exact{" "}
              <code>approved_total_paise</code>.
            </span>
          </li>
        </ol>

        <Notice>
          Only invoke checkout and private memory/profile tools in a trusted
          approval interface. Never pass <code>confirmation_id</code>,{" "}
          <code>challenge_id</code>, or <code>offer_id</code> to a model.
        </Notice>

        <div className="mcp-error-wrap">
          <table className="mcp-error-table">
            <thead>
              <tr>
                <th scope="col">Status / code</th>
                <th scope="col">Meaning</th>
              </tr>
            </thead>
            <tbody>
              {ERRORS.map((e) => (
                <tr key={e.code}>
                  <td>
                    <code>{e.code}</code>
                  </td>
                  <td>{e.meaning}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
