import Link from "next/link";
import { LiveOrder } from "./live-order";
import { useState, useEffect } from "react";
import { Check, ShieldCheck, Plus, Store, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Details } from "../checkout/details";
import { Spark } from "@/components/brand";
import { Notice, Food, Diet, SpiceMeter } from "@/components/common";
import { money } from "@/lib/shop";
import { approval, type Message, type Preview, type Tool } from "@/lib/chat";

const actions: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Checking menu and dietary preferences",
  view_cart: "Calculating total",
  add_to_cart: "Updating your cart",
  update_cart_item: "Updating quantity",
  replace_cart_item: "Replacing an item",
  remove_from_cart: "Removing an item",
  clear_cart: "Clearing your cart",
  get_preferences: "Checking your preferences",
  get_order_history: "Reading your order history",
  get_usual_order: "Checking current prices and availability",
  add_usual_to_cart: "Adding your meal",
  recall_memories: "Checking your remembered preferences",
  remember_memory: "Saving your preference",
  forget_memory: "Removing a remembered note",
  clear_all_memories: "Clearing saved memories",
  apply_profile_preference: "Updating your Profile",
  get_conversation_summaries: "Checking recent chats",
  preview_order: "Preparing order preview",
  place_order: "Processing your decision",
  track_order: "Tracking your order",
  cancel_order: "Cancelling your order",
};

function Activity({ tools }: { tools: Tool[] }) {
  return (
    <div className="activity">
      {tools.map((tool, i) => (
        <div key={i}>
          {tool.outcome === "RUNNING" ? (
            <span className="pulse" aria-hidden />
          ) : tool.outcome === "OK" ? (
            <Check size={14} />
          ) : (
            <TriangleAlert size={14} />
          )}
          <span>
            {actions[tool.name] ?? tool.name.replaceAll("_", " ")} ·{" "}
            {tool.outcome === "RUNNING"
              ? "In progress"
              : tool.outcome === "OK"
                ? "Done"
                : tool.outcome.replaceAll("_", " ")}
          </span>
          {tool.outcome !== "RUNNING" && <small>{tool.duration_ms} ms</small>}
        </div>
      ))}
    </div>
  );
}

type Props = {
  entry: Message;
  respond: (text: string) => void;
  active: boolean;
  stale: boolean;
  follow?: boolean;
};

function labels(lang?: string) {
  return (english: string, hindi: string, mixed: string, bengali: string) =>
    lang === "hi"
      ? hindi
      : lang === "hinglish"
        ? mixed
        : lang === "bn"
          ? bengali
          : english;
}

function Approval({ entry, active, stale, respond }: Props) {
  const { kind, data } = entry.data!;
  const t = labels(entry.data?.language);
  const second = kind === "second_approval";
  const review = data as Preview;
  const [expired, setExpired] = useState(
    () => !(Date.parse(review.expires_at) > Date.now()),
  );
  useEffect(() => {
    const timer = setTimeout(
      () => setExpired(true),
      Math.max(0, Date.parse(review.expires_at) - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [review.expires_at]);
  return (
    <div className={"decision" + (second ? " decision-warn" : "")}>
      <h3>
        <ShieldCheck size={20} />
        {second
          ? t(
              "Second approval",
              "दूसरी पुष्टि",
              "Doosri confirmation",
              "দ্বিতীয় সম্মতি",
            )
          : t("Order review", "ऑर्डर जाँचें", "Order dekhein", "অর্ডার দেখুন")}
      </h3>
      {second ? (
        <p>{entry.message}</p>
      ) : (
        <>
          <Details review={review} />
          {review.warnings.map((s) => (
            <Notice key={s}>{s.replaceAll("_", " ")}</Notice>
          ))}
          {review.requires_additional_confirmation && (
            <p className="text-sm font-semibold text-[#8a2f06]">
              Above ₹2,000 you’ll need a second approval.
            </p>
          )}
        </>
      )}
      {active &&
        (expired || stale ? (
          <>
            <p className="text-sm text-[#5e564e]">
              This review expired or your cart changed.
            </p>
            <Button onClick={() => respond("Preview my order")}>
              Review again
            </Button>
          </>
        ) : (
          <>
            <p className="fine tabular-nums">
              Simulated order · Expires at{" "}
              {new Date(review.expires_at).toLocaleTimeString()}
            </p>
            <div className="flex gap-2 flex-wrap">
              <Button variant="outline" onClick={() => respond("No")}>
                {t("Cancel", "रद्द करें", "Cancel", "বাতিল করুন")}
              </Button>
              <Button onClick={() => respond("Yes")}>
                {second
                  ? t(
                      "Confirm again",
                      "दोबारा पुष्टि करें",
                      "Dobara confirm karein",
                      "আবার নিশ্চিত করুন",
                    )
                  : t(
                      "Confirm order",
                      "पुष्टि करें",
                      "Confirm karein",
                      "নিশ্চিত করুন",
                    )}{" "}
                · {money(review.total_paise)}
              </Button>
            </div>
          </>
        ))}
    </div>
  );
}

export function ReplyCard(props: Props & { pending?: boolean }) {
  const { entry, active, respond, pending } = props;
  const info = entry.data;
  const t = labels(info?.language);
  const data = info?.data;
  const swap = !!data?.replacement_for;
  if (entry.role === "user")
    return <div className="user-line">{entry.message}</div>;
  return (
    <div className="response">
      <div className="speaker">
        <span className="speaker-badge" aria-hidden>
          <Spark size={14} />
        </span>
        Genie
      </div>
      {!!entry.tools?.length && <Activity tools={entry.tools} />}
      {pending && !entry.message && (
        <div className="thinking" role="status" aria-label="Waiting for Genie">
          <i />
          <i />
          <i />
        </div>
      )}
      {approval(entry) ? (
        <Approval {...props} />
      ) : data?.dishes?.length ? (
        <div>
          <p className="font-medium text-[#2c241e]">
            {swap
              ? t(
                  "Which milder option should I use instead?",
                  "कौन सा कम तीखा विकल्प रखें?",
                  "Kaunsa kam spicy option lun?",
                  "কোন কম ঝাল খাবার নেব?",
                )
              : info?.kind === "clarification"
                ? t(
                    "Which option should I add?",
                    "कौन सा जोड़ें?",
                    "Kaunsa add karun?",
                    "কোনটি যোগ করব?",
                  )
                : t(
                    "Here’s what I found for you.",
                    "ये विकल्प मिले।",
                    "Yeh options mile.",
                    "এই খাবারগুলো পেলাম।",
                  )}
          </p>
          <ol>
            {data.dishes.map((dish, i) => (
              <li className="dish-row" key={dish.dish_id}>
                <Food name={dish.name} cuisine={dish.cuisine} />
                <div className="min-w-0">
                  <Link
                    className="restaurant-link"
                    href={"/restaurants/" + dish.restaurant_id}
                  >
                    <Store size={12} />
                    {dish.restaurant}
                  </Link>
                  <strong>
                    {i + 1}. {dish.name}
                  </strong>
                  <Diet dish={dish} />
                  {!!dish.reasons?.length && (
                    <p className="dish-reasons">
                      {dish.reasons.slice(0, 2).map((reason) => (
                        <span key={reason} className="reason-chip">
                          {reason}
                        </span>
                      ))}
                    </p>
                  )}
                  <div className="dish-meta-row">
                    <SpiceMeter
                      level={dish.spice_level}
                      label={t("Spice", "तीखापन", "Mirch", "ঝাল")}
                    />
                    {!!dish.allergens?.length && (
                      <span className="allergen-note has-allergen">
                        Contains{" "}
                        {dish.allergens
                          .map((a) => a.replaceAll("_", " "))
                          .join(", ")}
                      </span>
                    )}
                  </div>
                </div>
                <div className="dish-price">
                  {money(dish.price_paise)}
                  {active && (
                    <button
                      className="add"
                      aria-label={(swap ? "Swap for " : "Add ") + dish.name}
                      onClick={() =>
                        respond(swap ? dish.dish_id : "Add " + dish.dish_id)
                      }
                    >
                      {swap
                        ? t("Swap", "बदलें", "Badlo", "বদলান")
                        : t("Add", "जोड़ें", "Add", "যোগ করুন")}{" "}
                      {!swap && <Plus size={14} />}
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </div>
      ) : info?.kind === "profile_save" ? (
        <div
          className={
            "decision" +
            (data?.profile_update?.loosens_safety ? " decision-warn" : "")
          }
        >
          <h3>
            <ShieldCheck size={20} />
            {data?.profile_update?.loosens_safety
              ? "Confirm permanent safety change"
              : "Save to permanent Profile?"}
          </h3>
          {data?.profile_update?.loosens_safety && (
            <Notice>
              This may loosen your saved safety settings. Only confirm if you
              meant to change your permanent Profile.
            </Notice>
          )}
          <p className="whitespace-pre-wrap">{entry.message}</p>
          {active && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => respond("No")}>
                Keep current Profile
              </Button>
              <Button onClick={() => respond("Yes")}>
                {data?.profile_update?.loosens_safety
                  ? "Confirm permanent change"
                  : "Save to Profile"}
              </Button>
            </div>
          )}
        </div>
      ) : info?.kind === "forget_all" ? (
        <div className="decision decision-warn">
          <h3>
            <TriangleAlert size={20} />
            Erase all saved memories?
          </h3>
          <p className="whitespace-pre-wrap">{entry.message}</p>
          {active && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => respond("No")}>
                Keep memories
              </Button>
              <Button onClick={() => respond("Yes")}>Erase all memory</Button>
            </div>
          )}
        </div>
      ) : info?.kind === "usual" ? (
        <div className="space-y-3">
          <p className="whitespace-pre-wrap">{entry.message}</p>
          {active && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => respond("No")}>
                No thanks
              </Button>
              <Button onClick={() => respond("Yes")}>Add meal to cart</Button>
            </div>
          )}
        </div>
      ) : info?.kind === "error" ? (
        <Notice>{entry.message}</Notice>
      ) : (
        <p className="whitespace-pre-wrap">{entry.message}</p>
      )}
      {props.follow && data?.order_id && (
        <LiveOrder key={data.order_id} id={data.order_id} />
      )}
      {data?.order_id && (
        <Link href={"/orders/" + data.order_id} className="text-link mt-2">
          Track order →
        </Link>
      )}
    </div>
  );
}
