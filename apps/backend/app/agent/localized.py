"""Render trusted reply templates around validated data, never translate catalog text."""

from typing import Any

from app.agent.streaming import clean_display, money

_QUESTIONS = {
    "No match on open menus here. Should I look for other dishes within your limits?": (
        "अभी खुले रेस्तराँ में यह नहीं मिला। आपकी शर्तों के अनुसार दूसरे व्यंजन ढूँढूँ?",
        "Abhi khule restaurants mein yeh nahi mila. Aapki limits mein doosre dishes dikhaun?",
        "এখন খোলা রেস্তোরাঁয় এটি মেলেনি। আপনার শর্ত মেনে অন্য খাবার খুঁজব?",
    ),
    "No matching restaurant is open right now. What else should I look for?": (
        "अभी इस पसंद का कोई रेस्तरां खुला नहीं है। और क्या ढूँढूँ?",
        "Abhi koi matching restaurant khula nahi hai. Aur kya dikhaun?",
        "এখন আপনার পছন্দের কোনো রেস্তোরাঁ খোলা নেই। আর কী খুঁজব?",
    ),
    "Which dish should replace it?": (
        "इसकी जगह कौन सा व्यंजन रखें?",
        "Iski jagah kya add karun?",
        "এর বদলে কোন খাবার যোগ করব?",
    ),
    "What is your maximum total in whole rupees?": (
        "पूरे रुपये में अधिकतम खर्च कितना है?",
        "Poore rupaye mein maximum budget kya hai?",
        "পুরো রুপিতে সর্বোচ্চ বাজেট কত?",
    ),
    "Which allergen should I exclude from your order?": (
        "किस चीज़ से एलर्जी है?",
        "Kis cheez se allergy hai?",
        "কীসে অ্যালার্জি আছে?",
    ),
    "Which order ID do you mean?": ("आपका ऑर्डर आईडी क्या है?", "Order ID kya hai?", "অর্ডার আইডি কী?"),
    "Which cart item do you mean?": (
        "कार्ट में कौन सी चीज़ बदलें?",
        "Cart mein kya badlun?",
        "কার্টে কোনটি বদলাব?",
    ),
    "That conflicts with your exclusions. Which other dish should I try?": (
        "इसमें ऐसी चीज़ है जिसे आपने मना किया है। और क्या दिखाऊँ?",
        "Ismein aapki mana ki hui cheez hai. Aur kya dikhaun?",
        "এতে আপনার নিষিদ্ধ উপাদান আছে। আর কী দেখাব?",
    ),
    "That conflicts with your diet. Which other dish should I try?": (
        "यह आपके आहार के अनुकूल नहीं है। और क्या दिखाऊँ?",
        "Yeh aapki diet se match nahi karta. Aur kya dikhaun?",
        "এটি আপনার খাদ্যাভ্যাসের উপযুক্ত নয়। আর কী দেখাব?",
    ),
    "That would exceed your limit. Would you like cheaper options?": (
        "यह बजट से ज़्यादा है। सस्ते विकल्प दिखाऊँ?",
        "Budget se zyada hai. Saste options dikhaun?",
        "এটি বাজেটের বেশি। সস্তা খাবার দেখাব?",
    ),
    "Please request a new review and use its confirmation button.": (
        "फिर से ऑर्डर देखें और पुष्टि का बटन दबाएँ।",
        "Order dobara dekhein aur confirm button dabayein.",
        "আবার অর্ডার দেখে নিশ্চিত করার বোতাম চাপুন।",
    ),
    "Erase all remembered notes, auto-learned signals, and chat summaries? "
    "Your Profile safety settings and order receipts will stay.": (
        "सभी सहेजे गए नोट्स, सीखी गई पसंद और चैट सारांश मिटाएँ? "
        "आपकी प्रोफ़ाइल सुरक्षा सेटिंग्स और ऑर्डर रसीदें सुरक्षित रहेंगी।",
        "Saare saved notes, auto-learned signals aur chat summaries mita dun? "
        "Aapki Profile safety settings aur receipts safe rahengi.",
        "সব সংরক্ষিত নোট, স্বয়ংক্রিয় পছন্দ ও চ্যাট সারাংশ মুছব? আপনার প্রোফাইল নিরাপত্তা সেটিংস ও রসিদ থেকে যাবে।",
    ),
    "Your cart is empty. What would you like to eat?": (
        "कार्ट खाली है। क्या खाना चाहेंगे?",
        "Cart khaali hai. Kya khana chahenge?",
        "কার্ট খালি। কী খেতে চান?",
    ),
    "What would you like to do next?": (
        "आप क्या करना चाहते हैं?",
        "Aap kya karna chahte hain?",
        "আপনি কী করতে চান?",
    ),
    "Nothing matched those filters. Which food or cuisine should I try instead?": (
        "कोई विकल्प नहीं मिला। और क्या दिखाऊँ?",
        "Koi match nahi mila. Aur kya dikhaun?",
        "কিছু মেলেনি। আর কী দেখাব?",
    ),
}


def render(language: str, kind: str, message: str, data: dict[str, Any]) -> str:
    if language not in {"hi", "hinglish", "bn"}:
        return message
    index = ("hi", "hinglish", "bn").index(language)

    def label(hi: str, mixed: str, bn: str) -> str:
        return (hi, mixed, bn)[index]

    if message in _QUESTIONS:
        return _QUESTIONS[message][index]
    if data.get("dishes"):
        dishes = [
            f"{n}. {clean_display(str(d['name']))} · {clean_display(str(d['restaurant']))} · "
            f"{money(d['price_paise'])} · "
            + label("तीखापन", "Mirch", "ঝাল")
            + f" {d['spice_level']}/5 · {d['eta_minutes']} "
            + label("मिनट", "min", "মিনিট")
            for n, d in enumerate(data["dishes"], 1)
        ]
        if data.get("replacement_for"):
            dishes.append(
                label(
                    "कौन सा कम तीखा विकल्प रखें?", "Kaunsa kam spicy option lun?", "কোন কম ঝাল খাবার নেব?"
                )
            )
        elif kind == "clarification":
            dishes.append(label("कौन सा जोड़ें?", "Kaunsa add karun?", "কোনটি যোগ করব?"))
        elif data.get("alternatives"):
            dishes.insert(
                0,
                label(
                    "यहाँ आपकी शर्तों के अनुसार अन्य विकल्प हैं:",
                    "Aapki limits mein yeh doosre options hain:",
                    "আপনার শর্ত মেনে অন্য বিকল্পগুলো:",
                ),
            )
        return "\n".join(dishes)
    total = label("कुल", "Total", "মোট") + " " + money(data.get("total_paise", 0))
    if kind in {"cart", "preview"}:
        if not data["items"]:
            return label("कार्ट खाली है।", "Cart khaali hai.", "কার্ট খালি।")
        lines = [clean_display(str(data["restaurant"]["name"]))]
        for item in data["items"]:
            lines.append(
                f"{item['quantity']} × {clean_display(str(item['name']))} × "
                f"{money(item['unit_price_paise'])} = "
                f"{money(item['line_total_paise'])}"
            )
        lines.extend(
            [
                label("उप-योग", "Subtotal", "খাবারের দাম")
                + " "
                + money(data["subtotal_paise"])
                + " · "
                + label("शुल्क", "Fees", "ফি")
                + " "
                + money(data["fees_paise"]),
                total,
            ]
        )
        if data.get("eta_minutes") is not None:
            lines.append(f"{data['eta_minutes']} " + label("मिनट", "minute", "মিনিট"))
        lines.extend(clean_display(str(w)) for w in data.get("warnings", []))
        if kind == "preview":
            address = data["delivery_address"]
            lines.append(
                f"{clean_display(str(address['address_line']))}, "
                f"{clean_display(str(address['city']))}"
            )
            lines.append(label("समय सीमा", "Valid till", "মেয়াদ") + " " + data["expires_at"])
            lines.append(
                label(
                    "क्या आप इस ऑर्डर की पुष्टि करते हैं?",
                    "Kya aap order confirm karte hain?",
                    "আপনি কি অর্ডার নিশ্চিত করছেন?",
                )
            )
        return "\n".join(lines)
    if kind == "second_approval":
        return (
            total
            + " · "
            + label(
                "क्या आप इस बड़े ऑर्डर की दोबारा पुष्टि करते हैं?",
                "Is bade order ko dobara confirm karenge?",
                "এই বড় অর্ডারটি আবার নিশ্চিত করবেন?",
            )
        )
    if kind == "placed":
        return (
            label("ऑर्डर हो गया", "Order ho gaya", "অর্ডার হয়েছে")
            + " · "
            + total
            + " · "
            + str(data["order_id"])
        )
    if kind == "tracking":
        return (
            label("ऑर्डर की स्थिति", "Order ka status", "অর্ডারের অবস্থা")
            + " · "
            + str(data["status"])
            + " · "
            + str(data["order_id"])
            + "\n"
            + message
        )
    if kind == "declined":
        return label("कार्ट में बदलाव नहीं हुआ।", "Cart mein badlav nahi hua.", "কার্টে পরিবর্তন হয়নি।")
    return message
