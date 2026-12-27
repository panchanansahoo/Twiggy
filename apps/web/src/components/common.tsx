"use client";
import { useRef, useEffect, useState, type ReactNode } from "react";
import {
  AlertCircle,
  Check,
  Copy,
  Leaf,
  X,
  Utensils,
  Clock3,
  Flame,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cuisines, type Dish } from "@/lib/shop";

export function CopyButton({
  value,
  label = "Copy",
  copiedLabel = "Copied",
  className = "",
}: {
  value: string;
  label?: string;
  copiedLabel?: string;
  className?: string;
}) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setState("copied");
    } catch {
      setState("failed");
    }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setState("idle"), 2000);
  }
  return (
    <Button
      type="button"
      variant="outline"
      className={className}
      onClick={() => void copy()}
    >
      {state === "copied" ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
      <span aria-live="polite">
        {state === "copied"
          ? copiedLabel
          : state === "failed"
            ? "Copy failed"
            : label}
      </span>
    </Button>
  );
}

export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dlg = ref.current!;
    dlg.showModal();
    return () => dlg.close();
  }, []);
  return (
    <dialog
      className="sheet"
      ref={ref}
      onCancel={onClose}
      aria-label={title}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="sheet-grabber" aria-hidden />
      <div className="sheet-body">
        <div className="sheet-header">
          <h2>{title}</h2>
          <button aria-label="Close" className="icon-btn" onClick={onClose}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function Notice({
  children,
  retry,
}: {
  children: ReactNode;
  retry?: () => void;
}) {
  return (
    <div className="notice" role="alert">
      <AlertCircle size={18} />
      <span>{children}</span>
      {retry && (
        <Button variant="outline" onClick={retry}>
          Retry
        </Button>
      )}
    </div>
  );
}

export function Skeleton({ n = 4 }: { n?: number }) {
  return (
    <div
      className={n === 1 ? "skeleton-stack" : "restaurant-grid"}
      role="status"
      aria-label="Loading"
    >
      <span className="sr-only">Loading</span>
      {Array.from({ length: n }, (_, i) => (
        <div className="skeleton-card" key={i}>
          <div className="skeleton skeleton-media" />
          <div className="skeleton skeleton-line skeleton-line-lg" />
          <div className="skeleton skeleton-line skeleton-line-sm" />
        </div>
      ))}
    </div>
  );
}

const kinds = [
  /dosa|upma/i,
  /paneer|butter chicken|rogan/i,
  /noodles|rice.*fried/i,
  /biryani/i,
  /puri|chaat|bhel/i,
  /salad|sprout|quinoa/i,
  /brownie|chocolate/i,
  /curry|crab|prawn/i,
  /idli|vada|sambar/i,
  /dal|paratha|bhature/i,
  /manchurian|kung pao|chilli/i,
  /rice|khichdi/i,
  /bhaji|pav|roll|dabeli/i,
  /grilled/i,
  /jamun|rasmalai|custard|chikki/i,
  /fish/i,
];
const indices = [3, 1, 0, 2, 4, 5, 6, 7];

export function Food({
  cuisine,
  name,
  variant = 0,
}: {
  cuisine?: string;
  name?: string;
  variant?: number;
}) {
  let i = name ? kinds.findIndex((re) => re.test(name)) : -1;
  if (name && /veg dum biryani|paneer biryani/i.test(name)) i = 11;
  if (i === -1 && cuisine)
    i = (indices[cuisines.indexOf(cuisine)] ?? 0) + (variant % 2) * 8;
  return (
    <div className="food" aria-hidden>
      {i < 0 ? (
        <Utensils />
      ) : (
        <span
          style={{
            backgroundPosition:
              ((i % 4) * 100) / 3 + "% " + (Math.floor(i / 4) * 100) / 3 + "%",
          }}
        />
      )}
    </div>
  );
}

export function SpiceMeter({ level, label = "Spice" }: { level: number; label?: string }) {
  const clamped = Math.max(0, Math.min(5, Math.round(level)));
  return (
    <span className="spice-meter" title={`${label} ${clamped}/5`}>
      <Flame size={12} aria-hidden />
      <span>
        {label} {clamped}/5
      </span>
      <span className="spice-dots" aria-hidden>
        {[1, 2, 3, 4, 5].map((step) => (
          <i key={step} className={step <= clamped ? "on" : undefined} />
        ))}
      </span>
    </span>
  );
}

export function Diet({ dish }: { dish: Dish }) {
  return (
    <div className="diet">
      <span className={"dot " + dish.veg_type}>
        {dish.veg_type === "veg"
          ? "Veg"
          : dish.veg_type === "egg"
            ? "Egg"
            : "Non-veg"}
      </span>
      {dish.jain_friendly && (
        <span className="diet-jain">
          <Leaf size={12} />
          Jain
        </span>
      )}
      {dish.eta_minutes != null && (
        <span className="time">
          <Clock3 size={12} />
          {dish.eta_minutes} min
        </span>
      )}
    </div>
  );
}
