import type { Metadata } from "next";
import { TrustLab } from "./trust-lab";

export const metadata: Metadata = {
  title: "Trust & Safety Lab · Twiggy Genie",
  description:
    "Interactively test Twiggy Genie's deterministic diet, allergen, budget, opening-hours, high-value approval, and prompt-injection guardrails live.",
};

export default function TrustPage() {
  return <TrustLab />;
}
