"use client";

import { useState, type FormEvent } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiBase } from "@/lib/api";
import {
  ArrowRight,
  Check,
  MapPin,
  LocateFixed,
  Plus,
  Pencil,
  Trash2,
  LogOut,
  SlidersHorizontal,
  ReceiptText,
  Cable,
  Eye,
  EyeOff,
} from "lucide-react";
import {
  api,
  type Profile,
  type Address,
  allergens,
  cities,
  diets,
  explain,
  quantity,
} from "@/lib/shop";
import { Button, buttonVariants } from "./ui/button";
import { useShop } from "@/app/providers";
import { CopyButton, Notice, Dialog, Skeleton } from "./common";
import { SignIn } from "./frame";
import { Spark } from "./brand";
import { MealMemory } from "./meal-memory";

function City({ city }: { city?: string }) {
  return (
    <label>
      City
      <select name="city" defaultValue={city || cities[0]}>
        {cities.map((c) => (
          <option key={c}>{c}</option>
        ))}
      </select>
    </label>
  );
}
export function Access({ signup = false }: { signup?: boolean }) {
  const { profile, cart } = useShop();
  const router = useRouter();
  const { changeUser } = useShop();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [show, toggle] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const data = new FormData(e.currentTarget);
    try {
      const res = await api<{ ok: boolean; profile?: Profile }>(
        signup ? "auth/signup" : "auth/login",
        "POST",
        Object.fromEntries(data),
      );
      const user = res.profile ?? (await api<Profile>("session"));
      changeUser(user);
      router.replace(signup ? "/onboarding" : "/");
    } catch (err) {
      setError(explain(err));
      setBusy(false);
    }
  }
  return (
    <main className="access wrap">
      <div aria-hidden className="access-image">
        <Image
          src="/feast.webp"
          alt=""
          fill
          sizes="(max-width: 767px) 0px, 46vw"
          className="access-photo-img"
        />
        <div className="access-scrim">
          <span className="inline-flex w-fit items-center gap-1.5 rounded-full border border-white/25 bg-white/12 px-3 py-1 text-[11px] font-bold tracking-[0.08em] text-white uppercase backdrop-blur-sm">
            <Spark size={12} /> Twiggy Genie
          </span>
          <h2>Local kitchens, guarded by your rules.</h2>
          <p>
            Save your diet, declared allergens, budgets, and addresses once.
            Genie validates every meal before checkout.
          </p>
        </div>
      </div>
      <div className="access-panel">
        <div className="brand-icon">
          <Spark size={30} />
        </div>
        <h1>{signup ? "Join Twiggy" : "Welcome back"}</h1>
        <p className="muted">
          {signup
            ? "Save your preferences and order with Genie."
            : "Sign in for your favourites, chats and orders."}
        </p>
        {profile?.is_evaluation && !!quantity(cart) && (
          <Notice>
            Guest items stay in this guest session and won’t transfer to another
            account.
          </Notice>
        )}
        <form method="post" className="fields" onSubmit={submit}>
          {signup && (
            <>
              <label>
                Name
                <input
                  name="name"
                  required
                  maxLength={100}
                  autoComplete="name"
                />
              </label>
              <City city={profile?.city} />
            </>
          )}
          <label>
            Email address
            <input type="email" name="email" autoComplete="email" required />
          </label>
          <label>
            Password
            <span className="password">
              <input
                type={show ? "text" : "password"}
                name="password"
                autoComplete={signup ? "new-password" : "current-password"}
                required
                minLength={signup ? 12 : 1}
                maxLength={128}
              />
              <button
                type="button"
                aria-label={show ? "Hide password" : "Show password"}
                onClick={() => toggle(!show)}
              >
                {show ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </span>
            {signup && (
              <span className="fine">Use at least 12 characters.</span>
            )}
          </label>
          {error && <Notice>{error}</Notice>}
          <Button type="submit" className="min-h-12" disabled={busy}>
            {busy ? "Please wait…" : signup ? "Create account" : "Sign in"}{" "}
            <ArrowRight />
          </Button>
        </form>
        <Link className="text-link" href={signup ? "/login" : "/signup"}>
          {signup
            ? "Already a member? Sign in"
            : "New to Twiggy? Create an account"}
        </Link>
        <Link className="muted text-xs" href="/">
          Continue as a guest
        </Link>
      </div>
    </main>
  );
}

function Coordinates({ address }: { address?: Address }) {
  const [lat, setLat] = useState(address?.lat || ""),
    [lng, setLng] = useState(address?.lng || ""),
    [error, setError] = useState("");
  function locate() {
    if (!navigator.geolocation) {
      setError("Enter coordinates manually on this device.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setLat(p.coords.latitude.toFixed(7));
        setLng(p.coords.longitude.toFixed(7));
        setError("");
      },
      () => setError("Location unavailable. Enter coordinates manually."),
      { timeout: 9000 },
    );
  }
  return (
    <>
      <Button variant="outline" onClick={locate}>
        <LocateFixed /> Use current location
      </Button>
      <div className="grid grid-cols-2 gap-3">
        <label>
          Latitude
          <input
            type="number"
            step="any"
            required
            min="-90"
            max="90"
            name="lat"
            value={lat}
            onChange={(e) => setLat(e.target.value)}
          />
        </label>
        <label>
          Longitude
          <input
            type="number"
            step="any"
            required
            min="-180"
            max="180"
            name="lng"
            value={lng}
            onChange={(e) => setLng(e.target.value)}
          />
        </label>
      </div>
      {error && <Notice>{error}</Notice>}
      <p className="fine">
        Coordinates are used for delivery estimates. Choose a point in your
        delivery city.
      </p>
    </>
  );
}

function Preferences({ user, onboard }: { user: Profile; onboard: boolean }) {
  const db = useQueryClient(),
    router = useRouter();
  const [busy, setBusy] = useState(false),
    [err, setErr] = useState(""),
    [saved, setSaved] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    const f = new FormData(e.currentTarget);
    try {
      const values = {
        name: f.get("name"),
        city: f.get("city"),
        diet: f.get("diet"),
        allergens: f.getAll("allergens"),
        budget: f.get("budget") ? Number(f.get("budget")) : null,
      };
      const result = await api<Profile>("profile", "PATCH", values);
      db.setQueryData(["profile"], result);
      void db.invalidateQueries();
      setSaved(true);
      if (onboard) router.push("/addresses");
    } catch (error) {
      setErr(explain(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form
      method="post"
      className="fields"
      onSubmit={submit}
      onChange={() => setSaved(false)}
    >
      <label>
        Name
        <input name="name" defaultValue={user.name} required maxLength={100} />
      </label>
      <City city={user.city} />
      <label>
        Diet
        <select name="diet" defaultValue={user.diet}>
          {Object.entries(diets).map(([id, title]) => (
            <option key={id} value={id}>
              {title}
            </option>
          ))}
        </select>
      </label>
      <fieldset>
        <legend className="mb-2">Allergens to exclude</legend>
        <div className="tags">
          {allergens.map((a) => (
            <label key={a} className="check">
              <input
                type="checkbox"
                name="allergens"
                value={a}
                defaultChecked={user.allergens.includes(a)}
              />
              {a.replace("_", " ")}
            </label>
          ))}
        </div>
      </fieldset>
      <p className="fine">
        We’ll filter declared allergens. Kitchens cannot guarantee against
        cross-contact.
      </p>
      <label>
        Default budget (₹)
        <input
          type="number"
          min="0"
          max="90071992547409"
          placeholder="No limit"
          name="budget"
          defaultValue={user.budget ?? ""}
        />
      </label>
      {err && <Notice>{err}</Notice>}
      {saved && (
        <div role="status" className="arrival">
          <Check size={15} />
          Preferences saved
        </div>
      )}
      <Button type="submit" disabled={busy} className="min-h-12">
        {onboard ? "Continue to addresses" : "Save preferences"} <ArrowRight />
      </Button>
    </form>
  );
}

function AccountAside({ profile }: { profile: Profile }) {
  const router = useRouter();
  const path = usePathname();
  const { changeUser } = useShop();
  const [err, setErr] = useState("");
  async function logout() {
    try {
      await api("auth/logout", "POST");
      changeUser(null);
      router.replace("/login");
    } catch (e) {
      setErr(explain(e));
    }
  }
  return (
    <aside className="block-card">
      <div className="brand-icon">
        <Spark />
      </div>
      <h2>{profile.is_evaluation ? "Guest" : profile.name}</h2>
      <p className="muted mb-5">
        {profile.email || "Temporary session"} · {profile.city}
      </p>
      <Link
        className="row-btn"
        href="/profile"
        aria-current={path === "/profile" || path === "/onboarding" ? "page" : undefined}
      >
        Preferences <SlidersHorizontal />
      </Link>
      <Link
        href="/addresses"
        className="row-btn"
        aria-current={path === "/addresses" ? "page" : undefined}
      >
        Delivery addresses <MapPin />
      </Link>
      <Link
        href="/orders"
        className="row-btn"
        aria-current={path.startsWith("/orders") ? "page" : undefined}
      >
        My orders <ReceiptText />
      </Link>
      <Link
        href="/mcp-guide"
        className="row-btn"
        aria-current={path === "/mcp-guide" ? "page" : undefined}
      >
        Connect with MCP <Cable />
      </Link>
      <button className="row-btn" onClick={logout}>
        Sign out <LogOut />
      </button>
      {err && <Notice>{err}</Notice>}
    </aside>
  );
}

export function Account({ onboard = false }: { onboard?: boolean }) {
  const { profile, pending } = useShop();
  if (pending)
    return (
      <main className="narrow">
        <Skeleton n={1} />
      </main>
    );
  if (!profile) return <SignIn />;
  return (
    <main className="account-layout wrap">
      <AccountAside profile={profile} />
      <section className="block-card">
        <span className="section-eyebrow">Account</span>
        <h1>{onboard ? "Make it yours" : "Your preferences"}</h1>
        <p className="muted mb-6 mt-2">
          Genie checks your choices before adding food to your cart.
        </p>
        {profile.is_evaluation ? (
          <>
            <p>
              Guest browsing includes all diets and has no declared allergens.
              Create an account to save your restrictions and addresses.
            </p>
            <Link href="/signup" className="text-link">
              Create account
            </Link>
          </>
        ) : (
          <Preferences key={profile.id} user={profile} onboard={onboard} />
        )}
        {!onboard && <MealMemory key={profile.id} owner={profile.id} />}
      </section>
    </main>
  );
}

function formatCoords(lat: string | null, lng: string | null) {
  const latNum = lat !== null && lat !== "" ? Number(lat) : Number.NaN;
  const lngNum = lng !== null && lng !== "" ? Number(lng) : Number.NaN;
  if (!Number.isFinite(latNum) || !Number.isFinite(lngNum)) return null;
  return `${latNum.toFixed(4)}, ${lngNum.toFixed(4)}`;
}

export function Addresses() {
  const { profile, pending } = useShop();
  const db = useQueryClient();
  const [edit, setEdit] = useState<Address | null | undefined>(undefined);
  const [remove, confirm] = useState<Address>();
  const [err, setErr] = useState(""),
    [busy, setBusy] = useState(false);
  const addresses = useQuery({
    queryKey: ["addresses", profile?.id],
    enabled: !!profile,
    queryFn: () => api<Address[]>("addresses"),
  });
  async function change(path: string, method: string, body?: object) {
    setBusy(true);
    setErr("");
    try {
      await api("addresses" + path, method, body);
      await db.invalidateQueries();
      setEdit(undefined);
      confirm(undefined);
    } catch (e) {
      setErr(explain(e));
    } finally {
      setBusy(false);
    }
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void change(edit ? "/" + edit.id : "", edit ? "PATCH" : "POST", {
      ...Object.fromEntries(data),
      is_default: data.has("is_default"),
    });
  }
  if (pending)
    return (
      <main className="narrow">
        <Skeleton n={1} />
      </main>
    );
  if (!profile || profile.is_evaluation) return <SignIn />;
  const saved = addresses.data ?? [];
  return (
    <main className="account-layout wrap">
      <AccountAside profile={profile} />
      <section className="block-card">
        <div className="address-head">
          <div className="address-head-copy">
            <span className="section-eyebrow">Account</span>
            <div className="address-title-row">
              <h1>Delivery addresses</h1>
              {!addresses.isLoading && !addresses.error && saved.length > 0 && (
                <span className="address-count tabular-nums">
                  {saved.length} saved
                </span>
              )}
            </div>
            <p className="muted address-sub">
              Delivery time and restaurant options use your default address.
            </p>
          </div>
          <Button
            className="address-add-btn"
            onClick={() => {
              setErr("");
              setEdit(null);
            }}
          >
            <Plus /> Add address
          </Button>
        </div>

        {addresses.isLoading ? (
          <Skeleton n={1} />
        ) : addresses.error ? (
          <Notice retry={() => void addresses.refetch()}>
            {explain(addresses.error)}
          </Notice>
        ) : saved.length === 0 ? (
          <div className="address-empty" role="status">
            <span className="address-empty-icon" aria-hidden>
              <MapPin size={24} strokeWidth={2} />
            </span>
            <h2>No saved addresses yet</h2>
            <p className="muted">
              Add a delivery location to see accurate ETAs and open kitchens near
              you.
            </p>
          </div>
        ) : (
          <div className="address-list" role="list">
            {saved.map((a) => {
              const coords = formatCoords(a.lat, a.lng);
              return (
                <article
                  role="listitem"
                  className={a.is_default ? "address is-default" : "address"}
                  key={a.id}
                >
                  <div className="address-main">
                    <span
                      className={
                        a.is_default ? "address-pin is-default" : "address-pin"
                      }
                      aria-hidden
                    >
                      <MapPin size={18} strokeWidth={2.1} />
                    </span>
                    <div className="address-body">
                      <div className="address-line-row">
                        <h3>{a.address_line}</h3>
                        {a.is_default && (
                          <span className="address-default-badge">
                            <Check size={12} strokeWidth={2.6} aria-hidden />
                            Default
                          </span>
                        )}
                      </div>
                      <p className="address-meta">
                        <span>{a.city}</span>
                        {coords && (
                          <>
                            <span className="meta-dot" aria-hidden>
                              ·
                            </span>
                            <span className="tabular-nums">{coords}</span>
                          </>
                        )}
                      </p>
                    </div>
                  </div>
                  <div className="address-actions">
                    {!a.is_default && (
                      <Button
                        disabled={busy}
                        variant="outline"
                        className="address-action-btn"
                        onClick={() =>
                          change("/" + a.id, "PATCH", { is_default: true })
                        }
                      >
                        <Check aria-hidden /> Make default
                      </Button>
                    )}
                    <Button
                      variant="outline"
                      className="address-action-btn"
                      onClick={() => {
                        setErr("");
                        setEdit(a);
                      }}
                    >
                      <Pencil aria-hidden /> Edit
                    </Button>
                    <Button
                      variant="ghost"
                      className="address-action-btn address-delete-btn"
                      onClick={() => {
                        setErr("");
                        confirm(a);
                      }}
                    >
                      <Trash2 aria-hidden /> Delete
                    </Button>
                  </div>
                </article>
              );
            })}
          </div>
        )}

        {err && !remove && edit === undefined && <Notice>{err}</Notice>}

        <div className="address-foot">
          <p className="fine">
            {saved.length === 0
              ? "Add an address to unlock accurate delivery estimates."
              : "Switch your default address anytime before checkout."}
          </p>
          <Link href="/explore" className="text-link">
            Explore restaurants <ArrowRight size={15} />
          </Link>
        </div>
      </section>

      {edit !== undefined && (
        <Dialog
          title={edit ? "Edit address" : "Add address"}
          onClose={() => setEdit(undefined)}
        >
          <form method="post" className="fields" onSubmit={submit}>
            <label>
              Delivery address
              <input
                name="address_line"
                autoComplete="street-address"
                placeholder="House or flat no., street, landmark"
                required
                maxLength={500}
                defaultValue={edit?.address_line}
              />
            </label>
            <City city={edit?.city || profile.city} />
            <Coordinates address={edit ?? undefined} />
            <label className="check">
              <input
                type="checkbox"
                name="is_default"
                defaultChecked={edit?.is_default ?? true}
              />
              Set as default address
            </label>
            {err && <Notice>{err}</Notice>}
            <Button type="submit" className="min-h-11" disabled={busy}>
              Save address
            </Button>
          </form>
        </Dialog>
      )}
      {remove && (
        <Dialog title="Delete address?" onClose={() => confirm(undefined)}>
          <div className="address-remove-preview">
            <p className="address-remove-title">{remove.address_line}</p>
            <p className="muted text-sm">{remove.city}</p>
          </div>
          <p className="fine mb-5">
            This removes the address from your saved delivery locations.
          </p>
          {err && <Notice>{err}</Notice>}
          <div className="flex flex-wrap justify-end gap-2.5">
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => confirm(undefined)}
            >
              Cancel
            </Button>
            <Button
              className="address-confirm-delete"
              onClick={() => change("/" + remove.id, "DELETE")}
              disabled={busy}
            >
              <Trash2 aria-hidden /> Delete address
            </Button>
          </div>
        </Dialog>
      )}
    </main>
  );
}

export function Guide() {
  const tokenPayload = JSON.stringify(
    {
      city: "Bengaluru",
      diet: "veg",
      allergens: ["peanuts"],
      budget: 500,
    },
    null,
    2,
  );
  const mcpUrl = `${apiBase}/mcp`;
  const inspectorCmd = `npx @modelcontextprotocol/inspector@2.20.0 --server-url ${mcpUrl} --transport http`;
  return (
    <main className="guide block-card">
      <div className="brand-icon">
        <Cable />
      </div>
      <h1>Connect to Twiggy</h1>
      <p>
        Connect directly to the Commerce API with a Streamable HTTP client.
        All orders are simulated.
      </p>
      <h2>1. Get a private session</h2>
      <p>
        Send the JSON profile below with <code>Content-Type: application/json</code>.
        Each request starts a separate guest account with an empty cart.
      </p>
      <div className="code-block">
        <pre aria-label="Token endpoint">POST {apiBase}/api/eval/token</pre>
        <CopyButton
          value={`${apiBase}/api/eval/token`}
          label="Copy URL"
          className="code-copy"
        />
      </div>
      <div className="code-block">
        <pre>{tokenPayload}</pre>
        <CopyButton value={tokenPayload} label="Copy JSON" className="code-copy" />
      </div>
      <h2>2. Connect your client</h2>
      <p>
        Use this exact endpoint with no trailing slash. You can also run MCP Inspector locally.
      </p>
      <div className="code-block">
        <pre aria-label="MCP endpoint">{mcpUrl}</pre>
        <CopyButton value={mcpUrl} label="Copy URL" className="code-copy" />
      </div>
      <div className="code-block">
        <pre>{inspectorCmd}</pre>
        <CopyButton value={inspectorCmd} label="Copy cmd" className="code-copy" />
      </div>
      <p>
        Set the Authorization header to <code>Bearer &lt;token&gt;</code> using
        your private token. Keep credentials out of chats and URLs.
      </p>
      <h2>3. Review your previous meals</h2>
      <p>
        Use <code>get_order_history</code> for receipts,{" "}
        <code>get_preferences</code> for patterns and{" "}
        <code>get_usual_order</code> for current prices. A suggestion needs a
        separate decision before adding it to your cart.
      </p>
      <h2>4. Explore the menu</h2>
      <p>
        List tools, then call <code>search_restaurants</code> and{" "}
        <code>get_menu</code>. Check the current cart with{" "}
        <code>view_cart</code>.
      </p>
      <Notice>
        Only use checkout tools in a trusted approval interface. Never send
        approval IDs to a model. Orders above ₹2,000 require a separate second
        decision.
      </Notice>
      <Link href="/genie" className={buttonVariants()}>
        Ask Genie
      </Link>
    </main>
  );
}
