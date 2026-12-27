"use client";
import { useEffect, useMemo, useState, useRef, useSyncExternalStore, type FormEvent } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUp,
  ArrowRight,
  Star,
  Clock3,
  Heart,
  Flame,
  Leaf,
  Timer,
  Search,
  SlidersHorizontal,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  X,
} from "lucide-react";
import { useShop } from "@/app/providers";
import {
  api,
  cuisines,
  prompts,
  explain,
  type Venue,
  type Dish,
  money,
} from "@/lib/shop";
import { Dialog, Food, Notice, Skeleton, Diet } from "./common";
import { Spark } from "./brand";
import { Button } from "@/components/ui/button";
import { Add } from "./cart";

function Hero() {
  const router = useRouter();
  const { ask } = useShop();
  const [query, set] = useState("");
  function start(text: string) {
    ask(text);
    router.push("/genie");
  }
  return (
    <section className="hero">
      <div className="hero-photo">
        <Image
          src="/feast.webp"
          alt="Biryani, paneer curry and naan"
          fill
          preload
          fetchPriority="high"
          sizes="(max-width: 767px) 44vw, 54vw"
          className="hero-photo-img"
        />
      </div>
      <div className="hero-copy">
        <h1>
          What are you
          <br />
          <em>craving today?</em>
        </h1>
        <form
          className="ask-bar"
          onSubmit={(e) => {
            e.preventDefault();
            start(query.trim());
          }}
        >
          <Spark size={26} />
          <input
            id="hero-ask-genie"
            name="prompt"
            aria-label="Ask Genie"
            value={query}
            onChange={(e) => set(e.target.value)}
            maxLength={1500}
            placeholder="Ask Genie for food ideas…"
          />
          <button aria-label="Send to Genie">
            <ArrowUp strokeWidth={2.4} />
          </button>
        </form>
        <div className="quick">
          {[Flame, Leaf, Timer].map((Icon, i) => (
            <button key={i} onClick={() => start(prompts[i])}>
              <Icon size={16} />
              <span className="hidden md:inline">
                {["Spicy veg under ₹300", "Jain dinner", "Under 30 min"][i]}
              </span>
              <span className="md:hidden">
                {["Spicy veg", "Jain", "30 min"][i]}
              </span>
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
function Cuisines({
  value,
  select,
}: {
  value: string;
  select: (v: string) => void;
}) {
  const rail = useRef<HTMLDivElement>(null);
  const [start, setStart] = useState(0);
  const shift = (dir: number) => {
    if (!rail.current) return;
    if (rail.current.scrollWidth > rail.current.clientWidth)
      rail.current.scrollBy({
        left: dir * rail.current.clientWidth * 0.72,
        behavior: "smooth",
      });
    else setStart((start + 8 + dir) % 8);
  };
  return (
    <section className="categories">
      <div className="section-heading">
        <h2>Explore by cuisine</h2>
        <div className="flex gap-2">
          <button
            className="round"
            aria-label="Previous cuisines"
            onClick={() => shift(-1)}
          >
            <ChevronLeft />
          </button>
          <button
            className="round"
            aria-label="Next cuisines"
            onClick={() => shift(1)}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      <div ref={rail} className="category-rail">
        {cuisines.map((_, offset) => {
          const i = (offset + start) % 8;
          const c = cuisines[i];
          return (
            <button
              key={c}
              onClick={() => select(value === c ? "" : c)}
              aria-pressed={value === c}
            >
              <span
                className="cuisine-img"
                style={{
                  backgroundPosition:
                    ((i % 4) * 100) / 3 + "% " + (i >= 4 ? 100 : 0) + "%",
                }}
              />
              {c}
            </button>
          );
        })}
      </div>
    </section>
  );
}

function Restaurant({
  r,
  variant,
  isSaved,
  onToggle,
}: {
  r: Venue;
  variant: number;
  isSaved: boolean;
  onToggle: (id: string) => void;
}) {
  const [dish] = r.matching_dishes;
  const eta = r.min_eta_minutes ?? dish?.eta_minutes ?? null;
  const minPrice =
    r.min_price_paise ??
    (r.matching_dishes.length
      ? Math.min(...r.matching_dishes.map((d) => d.price_paise))
      : null);
  return (
    <article className="venue">
      <Link href={"/restaurants/" + r.id}>
        <div className="cover">
          <Food cuisine={r.cuisine} variant={variant} />
          <span className={"eta" + (!r.is_open ? " closed" : "")}>
            <Clock3 size={14} />
            {!r.is_open
              ? "Closed"
              : eta != null
                ? eta + " min"
                : "Open now"}
          </span>
        </div>
        <div className="venue-copy">
          <div className="flex gap-2 justify-between items-start">
            <h3>{r.name}</h3>
            <span className="rating">
              <Star fill="currentColor" size={13} />
              {r.rating.toFixed(1)}
            </span>
          </div>
          <p>
            {r.cuisine}
            {minPrice !== null && " · From " + money(minPrice)}
          </p>
        </div>
      </Link>
      <button
        className="heart"
        aria-label={"Save " + r.name}
        aria-pressed={isSaved}
        onClick={() => onToggle(r.id)}
      >
        <Heart size={18} fill={isSaved ? "currentColor" : "none"} />
      </button>
    </article>
  );
}
type Relaxation = {
  key: "open_now" | "max_price" | "max_eta" | "spice" | "min_rating";
  label: string;
  match_count: number;
  next_value: string | null;
};
type Result = {
  restaurants: Venue[];
  total_pages: number;
  total: number;
  safe_relaxations?: Relaxation[];
};
const empty = {
  vegetarian: false,
  jain_friendly: false,
  open_now: false,
  max_price: "",
  max_eta: "",
  min_rating: "",
};
export function Discovery({
  home = false,
  initialQuery = "",
  initialCuisine = "",
}: {
  home?: boolean;
  initialQuery?: string;
  initialCuisine?: string;
}) {
  const { profile, pending, error } = useShop();
  const [term, setTerm] = useState(initialQuery);
  const [word, setWord] = useState(initialQuery);
  const [cuisine, choose] = useState(initialCuisine);
  const [sort, order] = useState("recommended");
  const [filters, apply] = useState(empty);
  const [page, setPage] = useState(1);
  const [dialog, open] = useState(false);
  const [saved, showSaved] = useState(false);
  const [favVersion, bumpFav] = useState(0);
  const section = useRef<HTMLElement>(null);
  const hydrated = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );
  const favourites = useMemo(() => {
    void favVersion;
    const next = new Set<string>();
    if (!hydrated || !profile?.id) return next;
    const prefix = "twiggy:favourite:" + profile.id + ":";
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith(prefix) && localStorage.getItem(k) === "1") {
          next.add(k.slice(prefix.length));
        }
      }
    } catch {
      // Ignore storage access errors in restricted browser modes.
    }
    return next;
  }, [hydrated, profile?.id, favVersion]);
  function toggleFavourite(id: string) {
    if (!profile?.id) return;
    const key = "twiggy:favourite:" + profile.id + ":" + id;
    try {
      if (favourites.has(id)) localStorage.removeItem(key);
      else localStorage.setItem(key, "1");
    } catch {
      // Ignore storage access errors in restricted browser modes.
    }
    bumpFav((n) => n + 1);
  }
  useEffect(() => {
    if (home) return;
    const params = new URLSearchParams(window.location.search);
    if (term) params.set("query", term);
    else params.delete("query");
    if (cuisine) params.set("cuisine", cuisine);
    else params.delete("cuisine");
    const next = params.toString();
    const url = window.location.pathname + (next ? "?" + next : "");
    window.history.replaceState(null, "", url);
  }, [home, term, cuisine]);
  const qs = new URLSearchParams({
    query: term,
    cuisine,
    sort,
    page: String(page),
    page_size: saved ? "50" : home ? "8" : "12",
    summary: "true",
  });
  if (!term) qs.delete("query");
  if (!cuisine) qs.delete("cuisine");
  Object.entries(filters).forEach(([k, v]) => {
    if (v) qs.set(k, String(v));
  });
  const count = Object.values(filters).filter(Boolean).length;
  const result = useQuery({
    queryKey: ["restaurants", profile?.id, qs.toString()],
    queryFn: ({ signal }) =>
      api<Result>("restaurants?" + qs, "GET", undefined, signal),
    enabled: !!profile,
  });
  const venues = result.data?.restaurants.filter(
    (r) => !saved || favourites.has(r.id),
  );
  const seenCuisines = new Map<string, number>();
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setPage(1);
    setTerm(word.trim());
  }
  function reset() {
    setWord("");
    setTerm("");
    apply(empty);
    choose("");
    setPage(1);
    showSaved(false);
  }
  function scroll() {
    section.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  return (
    <main className="wrap discovery">
      {home ? (
        <Hero />
      ) : (
        <div className="explore-title">
          <h1>Explore restaurants</h1>
          <Link href="/genie" className="text-link">
            <Spark /> Ask Genie
          </Link>
        </div>
      )}
      {!home && (
        <form onSubmit={submit} className="search">
          <Search size={20} />
          <input
            id="explore-search"
            name="query"
            placeholder="Search dishes, restaurants or cuisines"
            aria-label="Search restaurants and dishes"
            value={word}
            onChange={(e) => setWord(e.target.value)}
          />
          <Button type="submit">Search</Button>
        </form>
      )}
      <Cuisines
        value={cuisine}
        select={(c) => {
          choose(c);
          setPage(1);
          scroll();
        }}
      />
      <section className="venue-section" ref={section}>
        <div className="section-heading">
          <h2>
            {cuisine
              ? cuisine + " restaurants"
              : saved
                ? "Saved restaurants"
                : "Restaurants near you"}
          </h2>
          <div className="filters">
            <button className="pill" onClick={() => open(true)}>
              <SlidersHorizontal />
              Filters{count > 0 ? " · " + count : ""}
            </button>
            <label className="sort">
              <select
                aria-label="Sort restaurants"
                value={sort}
                onChange={(e) => {
                  order(e.target.value);
                  setPage(1);
                }}
              >
                <option value="recommended">Recommended</option>
                <option value="rating_desc">Top rated</option>
                <option value="eta_asc">Fastest</option>
                <option value="price_asc">Lowest price</option>
              </select>
              <ChevronDown />
            </label>
            {home && (
              <Link className="text-link" href="/explore">
                View all <ArrowRight size={16} />
              </Link>
            )}
          </div>
        </div>
        {(cuisine || count > 0 || saved || term) && (
          <button className="reset" onClick={reset}>
            <X size={15} />
            Clear filters {term ? " · " + term : ""}
          </button>
        )}
        {pending || (!error && result.isPending) ? (
          <Skeleton />
        ) : result.error ? (
          <Notice retry={() => void result.refetch()}>
            {explain(result.error)}
          </Notice>
        ) : !venues?.length ? (
          <div className="empty">
            <Search />
            <h3>No matching restaurants</h3>
            <p>
              Try another dish or adjust a non-safety filter. Dietary and
              allergen rules are never relaxed.
            </p>
            {(result.data?.safe_relaxations?.length ?? 0) > 0 && (
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                {result.data!.safe_relaxations!.map((item) => (
                  <Button
                    key={item.key}
                    variant="outline"
                    onClick={() => {
                      setPage(1);
                      if (item.key === "open_now") {
                        apply((prev) => ({ ...prev, open_now: false }));
                      } else if (item.key === "max_price" && item.next_value) {
                        apply((prev) => ({
                          ...prev,
                          max_price: item.next_value!,
                        }));
                      } else if (item.key === "max_eta" && item.next_value) {
                        apply((prev) => ({
                          ...prev,
                          max_eta: item.next_value!,
                        }));
                      } else if (item.key === "min_rating") {
                        apply((prev) => ({ ...prev, min_rating: "" }));
                      }
                    }}
                  >
                    {item.label} · {item.match_count}{" "}
                    {item.match_count === 1 ? "venue" : "venues"}
                  </Button>
                ))}
              </div>
            )}
            <Button variant="outline" onClick={reset}>
              Clear filters
            </Button>
          </div>
        ) : (
          <div className="restaurant-grid">
            {venues.map((r) => {
              const variant = seenCuisines.get(r.cuisine) ?? 0;
              seenCuisines.set(r.cuisine, variant + 1);
              return (
                <Restaurant
                  isSaved={favourites.has(r.id)}
                  onToggle={toggleFavourite}
                  key={r.id}
                  r={r}
                  variant={variant}
                />
              );
            })}
          </div>
        )}
        {(result.data?.total_pages ?? 0) > 1 && (
          <div className="pager">
            <Button
              variant="outline"
              disabled={page <= 1}
              onClick={() => {
                setPage(page - 1);
                scroll();
              }}
            >
              Previous
            </Button>{" "}
            {page} / {result.data?.total_pages}{" "}
            <Button
              variant="outline"
              disabled={page >= result.data!.total_pages}
              onClick={() => {
                setPage(page + 1);
                scroll();
              }}
            >
              Next
            </Button>
          </div>
        )}
      </section>
      {dialog && (
        <Dialog title="Filter restaurants" onClose={() => open(false)}>
          <form
            className="fields"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              apply({
                open_now: f.has("open_now"),
                vegetarian: f.has("vegetarian"),
                jain_friendly: f.has("jain_friendly"),
                max_eta: String(f.get("max_eta")),
                max_price: String(f.get("max_price")),
                min_rating: String(f.get("min_rating")),
              });
              showSaved(f.has("saved"));
              setPage(1);
              open(false);
            }}
          >
            {Object.entries({
              open_now: "Open now",
              vegetarian: "Vegetarian",
              jain_friendly: "Jain friendly",
              saved: "Saved on this device",
            }).map(([k, label]) => (
              <label className="check" key={k}>
                <input
                  type="checkbox"
                  name={k}
                  defaultChecked={
                    k === "saved" ? saved : !!filters[k as keyof typeof empty]
                  }
                />
                {label}
              </label>
            ))}
            <label>
              Maximum dish price (₹)
              <input
                name="max_price"
                type="number"
                min="0"
                defaultValue={filters.max_price}
              />
            </label>
            <label>
              Delivery within (minutes)
              <input
                name="max_eta"
                type="number"
                min="1"
                defaultValue={filters.max_eta}
              />
            </label>
            <label>
              Minimum rating
              <input
                name="min_rating"
                type="number"
                step="0.1"
                min="0"
                max="5"
                defaultValue={filters.min_rating}
              />
            </label>
            <Button type="submit">Apply filters</Button>
            <Button
              variant="ghost"
              onClick={() => {
                reset();
                open(false);
              }}
            >
              Reset
            </Button>
          </form>
        </Dialog>
      )}
    </main>
  );
}

export function Menu({ id }: { id: string }) {
  const { profile, cartError, refreshCart } = useShop();
  const [search, setSearch] = useState("");
  const [veg, setVeg] = useState(false);
  const menu = useQuery({
    queryKey: ["menu", id, profile?.id],
    enabled: !!profile,
    queryFn: () =>
      api<{ restaurant: Venue; dishes: Dish[] }>(
        "restaurants/" + id + "/menu?page_size=50",
      ),
  });
  if (menu.error)
    return (
      <main className="wrap my-8">
        <Notice retry={() => void menu.refetch()}>{explain(menu.error)}</Notice>
      </main>
    );
  if (!menu.data)
    return (
      <main className="wrap my-8">
        <Skeleton />
      </main>
    );
  const { restaurant: r, dishes } = menu.data;
  const rows = dishes.filter(
    (d) =>
      (!veg || d.veg_type === "veg") &&
      d.name.toLowerCase().includes(search.toLowerCase()),
  );
  return (
    <main className="wrap menu-page">
      <Link href="/explore" className="text-link">
        <ChevronLeft size={16} /> All restaurants
      </Link>
      <section className="menu-head">
        <div>
          <span className="rating">
            <Star fill="currentColor" size={14} />
            {r.rating.toFixed(1)}
          </span>
          <h1>{r.name}</h1>
          <p>
            {r.cuisine} · {r.city}
          </p>
          <p className="muted">
            {r.is_open ? "Open" : "Closed"} · {r.open_hours} IST
          </p>
        </div>
        <Food cuisine={r.cuisine} />
      </section>
      <div className="menu-search">
        <label className="search">
          <Search size={18} />
          <input
            aria-label="Search this menu"
            value={search}
            placeholder="Search this menu"
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <button
          className="pill"
          aria-pressed={veg}
          onClick={() => setVeg(!veg)}
        >
          <Leaf />
          Veg only
        </button>
      </div>
      {cartError && <Notice retry={refreshCart}>{cartError}</Notice>}
      <h2>
        Menu <span className="muted">({rows.length})</span>
      </h2>
      <p className="fine my-3">
        Filtered by your preferences. Photos illustrate the cuisine. Kitchens
        cannot guarantee against cross-contact.
      </p>
      {!rows.length && (
        <div className="empty">No dishes match these filters.</div>
      )}
      <div className="menu-grid">
        {rows.map((d) => (
          <article key={d.id} className="menu-item">
            <div>
              <Diet dish={d} />
              <h3>{d.name}</h3>
              <strong>{money(d.price_paise)}</strong>
              <p className="fine">
                Spice {d.spice_level}/5 ·{" "}
                {d.allergens?.length
                  ? "Contains " +
                    d.allergens.map((a) => a.replaceAll("_", " ")).join(", ")
                  : d.allergens
                    ? "No listed allergens"
                    : "Allergens unknown"}
              </p>
            </div>
            <div className="menu-art">
              <Food name={d.name} cuisine={r.cuisine} />
              <Add dish={d} />
            </div>
          </article>
        ))}
      </div>
    </main>
  );
}
