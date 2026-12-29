"use client";

import {
  createContext,
  useContext,
  useRef,
  useState,
  useEffect,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { api, explain, Problem, type Cart, type Profile } from "@/lib/shop";
import { Frame } from "@/components/frame";

type Shop = {
  profile?: Profile | null;
  changeUser: (profile: Profile | null) => void;
  pending: boolean;
  waking: boolean;
  error: string;
  offline: boolean;
  cart?: Cart;
  updating: boolean;
  cartError: string;
  update: (path: string, method: string, body?: object) => Promise<boolean>;
  reload: () => void;
  refreshCart: () => void;
  cartChanged: (value?: Cart) => void;
  guest: (city: string) => Promise<void>;
  drawer: boolean;
  setDrawer: (open: boolean) => void;
  ask: (text: string) => void;
  takePrompt: () => string;
};
const Store = createContext<Shop | null>(null);
export function useShop() {
  return useContext(Store)!;
}

const isWakingError = (error: unknown) =>
  (error instanceof Problem && error.code === "BACKEND_STARTING") ||
  (error instanceof Error && error.name === "TimeoutError");

/** Pick Mumbai during the 23:00–02:00 IST window when its late-night venues remain open. */
function defaultGuestCity(now: Date = new Date()): string {
  try {
    const raw = new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Kolkata",
      hour: "numeric",
      hour12: false,
    }).format(now);
    const hour = Number.parseInt(raw, 10) % 24;
    if (hour === 23 || hour === 0 || hour === 1) return "Mumbai";
  } catch {
    /* Fall back to Bengaluru if Intl timezone formatting is unavailable. */
  }
  return "Bengaluru";
}

function Session({ children }: { children: ReactNode }) {
  const db = useQueryClient();
  const path = usePathname();
  const [offline, setOffline] = useState(false);
  const [expired, setExpired] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const queue = useRef("");
  const sessions = useRef<BroadcastChannel | null>(null);
  const router = useRouter();
  const auth = useQuery({
    queryKey: ["profile"],
    queryFn: ({ signal }) =>
      api<Profile | null>(
        "session",
        "GET",
        undefined,
        AbortSignal.any([signal, AbortSignal.timeout(15_000)]),
      ),
    enabled: path !== "/status",
    // Only the read-only session check can retry while the server wakes.
    retry: (failures, error) => failures < 8 && isWakingError(error),
    retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 12_000),
  });
  function changeUser(user: Profile | null) {
    queue.current = "";
    setDrawer(false);
    setExpired(false);
    edit.reset();
    db.removeQueries({ predicate: (q) => q.queryKey[0] !== "profile" });
    db.setQueryData(["profile"], user);
    sessions.current?.postMessage("changed");
  }
  const guest = async (city: string) => {
    const res = await api<{ ok: boolean; profile?: Profile }>(
      "guest",
      "POST",
      { city, diet: "nonveg", allergens: [] },
    );
    changeUser(res.profile ?? (await api<Profile>("session")));
  };
  const browse =
    path === "/" ||
    path === "/explore" ||
    path.startsWith("/restaurants/") ||
    path === "/genie" ||
    path === "/groups" ||
    path.startsWith("/groups/");
  const boot = useQuery({
    queryKey: ["guest"],
    // This is a POST creating a new owner. Never repeat it on focus or reconnect.
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    enabled: !!(browse && auth.data === null && !expired),
    queryFn: async () => {
      const res = await api<{ ok: boolean; profile?: Profile }>(
        "guest",
        "POST",
        {
          city: defaultGuestCity(),
          diet: "nonveg",
          allergens: [],
        },
      );
      const p = res.profile ?? (await api<Profile>("session"));
      db.setQueryData(["profile"], p);
      return true;
    },
    gcTime: 0,
  });
  const profile = auth.data;
  const cartKey = ["cart", profile?.id];
  const cart = useQuery({
    queryKey: cartKey,
    queryFn: ({ signal }) => api<Cart>("cart", "GET", undefined, signal),
    enabled: !!profile,
    refetchInterval: 30000,
  });
  function cartChanged(value?: Cart) {
    if (!profile || db.getQueryData<Profile>(["profile"])?.id !== profile.id)
      return;
    void db.cancelQueries({ queryKey: cartKey });
    if (value)
      db.setQueryData<Cart>(cartKey, (previous) =>
        previous &&
        previous.cart_id === value.cart_id &&
        previous.cart_version > value.cart_version
          ? previous
          : value,
      );
    sessions.current?.postMessage("cart");
    void db.invalidateQueries({ queryKey: cartKey });
  }
  const edit = useMutation({
    mutationFn: ({
      path,
      method,
      body,
    }: {
      path: string;
      method: string;
      body?: object;
    }) => api<Cart>(path, method, body),
    onSuccess: cartChanged,
    onError: () => cartChanged(),
  });
  useEffect(() => {
    const channel = new BroadcastChannel("twiggy-session");
    sessions.current = channel;
    channel.onmessage = ({ data }) => {
      if (data === "changed") window.location.reload();
      if (data === "cart") void db.invalidateQueries({ queryKey: ["cart"] });
    };
    const sync = () => setOffline(!navigator.onLine);
    const end = () => {
      setExpired(true);
      db.setQueryData(["profile"], null);
      db.removeQueries({ predicate: (q) => q.queryKey[0] !== "profile" });
      setDrawer(false);
    };
    sync();
    window.addEventListener("offline", sync);
    window.addEventListener("online", sync);
    window.addEventListener("twiggy-expired", end);
    return () => {
      sessions.current = null;
      channel.close();
      window.removeEventListener("offline", sync);
      window.removeEventListener("online", sync);
      window.removeEventListener("twiggy-expired", end);
    };
  }, [db]);
  const error = auth.error || (browse && !profile && boot.error);
  const state: Shop = {
    profile,
    changeUser,
    cart: cart.data,
    drawer,
    setDrawer,
    offline,
    pending: auth.isPending || boot.isFetching,
    waking:
      auth.isPending && auth.failureCount > 0 && isWakingError(auth.failureReason),
    error:
      expired && !profile && path !== "/login" && path !== "/signup"
        ? "Session expired. Sign in again."
        : error
          ? explain(error)
          : "",
    updating: edit.isPending,
    cartError:
      edit.error || cart.error ? explain(edit.error || cart.error) : "",
    update: async (path, method, body) => {
      try {
        await edit.mutateAsync({ path, method, body });
        return true;
      } catch {
        return false;
      }
    },
    reload: () => {
      if (expired) {
        router.push("/login");
        return;
      }
      if (boot.error && !profile) {
        // A lost response may already have set the HttpOnly cookie.
        void auth.refetch().then(({ data, isSuccess }) => {
          if (isSuccess && data === null) void boot.refetch();
        });
        return;
      }
      void db.invalidateQueries();
    },
    guest,
    cartChanged,
    refreshCart: () => {
      edit.reset();
      void db.invalidateQueries({ queryKey: ["cart"] });
    },
    ask: (text) => {
      queue.current = text;
    },
    takePrompt: () => {
      const value = queue.current;
      queue.current = "";
      return value;
    },
  };
  return (
    <Store.Provider value={state}>
      <Frame>{children}</Frame>
    </Store.Provider>
  );
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: false,
            staleTime: 15000,
            refetchOnWindowFocus: true,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <Session>{children}</Session>
    </QueryClientProvider>
  );
}
