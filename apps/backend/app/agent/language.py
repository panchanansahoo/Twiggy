"""Normalize supported food requests before the existing deterministic parser.

Approval is always checked against the original text. This module has no tools.
"""

import re
import unicodedata
from dataclasses import dataclass

from app.agent.constraints import TAGS


@dataclass(frozen=True)
class Request:
    text: str
    language: str
    problem: str = ""


# Whole tokens, including combining marks in Indic scripts.
_GROUPS = {
    "veg": "शाकाहारी वेज নিরামিষ ভেজ shakahari shaakahari",
    "nonveg": "मांसाहारी नॉनवेज আমিষ nonvegetarian mansahari",
    "jain": "जैन জৈন",
    "eggetarian": "एगेटेरियन এগেটেরিয়ান",
    "peanut": "मूंगफली मूँगफली पीनट पीनट्स moongfali mungfali moongphali mungphali চিনাবাদাম চীনাবাদাম",
    "nuts": "मेवे বাদাম",
    "milk": "दूध dudh doodh দুধ",
    "dairy": "डेयरी দুগ্ধ",
    "egg": "अंडा अंडे anda ande ডিম",
    "soy": "सोया সয়া সয়াবিন",
    "gluten": "ग्लूटेन গ্লুটেন",
    "shellfish": "शेलफिश শেলফিশ",
    "allergy": "एलर्जी অ্যালার্জি",
    "vegan": "वीगन ভেগান",
    "meat": "मांस maans মাংস",
    "fish": "मछली machhli মাছ",
    "chicken": "चिकन মুরগি চিকেন",
    "spicy": "तीखा तीखी मसालेदार teekha tikha chatpata ঝাল মশলাদার স্পাইসি स्पाइसी",
    "mild": "हल्का হালকা",
    "kam": "कम কম kum",
    "thoda": "थोड़ा थोड़ा थोड़ा একটু",
    "food": "खाना खाने খাবার খাবারটা khana khaana ফুড फूड",
    "paneer": "पनीर পনির",
    "biryani": "बिरयानी बिरিয়ানি বিরিয়ানি",
    "dosa": "डोसा দোসা",
    "rice": "चावल ভাত",
    "roti": "रोटी রুটি",
    "pizza": "पिज्जा पिज़्ज़ा পিৎজা",
    "show": "दिखाओ दिखाइए dikhao dikhaiye দেখাও দেখান বলো batao बताओ",
    "want": "मुझे हमको चाहिए চাই আমাকে mujhe muje chahiye chahie chahiyeh",
    "find": "ढूंढो খুঁজে",
    "recommend": "सुझाओ সাজেস্ট",
    "menu": "मेन्यू मेनू মেনু",
    "cart": "कार्ट কার্ট",
    "total": "कुल कुलकितना মোট टोटल",
    "order": "ऑर्डर आर्डर অর্ডার",
    "status": "स्टेटस स्थिति স্ট্যাটাস অবস্থা",
    "delivery": "डिलीवरी ডেলিভারি",
    "checkout": "चेकआउट চেকআউট",
    "add": "जोड़ो जोड़ें जोडो डालो डाल ए़ड ऐड jodo daalo dalo যোগ অ্যাড",
    "remove": "हटाओ हटा hatao hata সরাও সরিয়ে বাদ",
    "clear": "खाली খালি",
    "it": "इसको इसे ये यह isko ise এটা এটা‌কে এটাকে",
    "first": "पहला पहले pehla pehli প্রথম",
    "second": "दूसरा दूसरी dusra doosra দ্বিতীয়",
    "third": "तीसरा teesra তৃতীয়",
    "minutes": "मिनट मिनटों মিনিট minute",
    "rupees": "रुपये रुपए रुपया रुपयों रु rupaye rupay rupaiye रुपये টাকা टाका টাকার রুপি রুপির",
    "budget": "बजट বাজেট",
    "andar": "अंदर भीतर মধ্যে andar andarhi",
    "tak": "तक পর্যন্ত",
    "se": "से থেকে",
    "bina": "बिना ছাড়া ছাড়া bagair",
    "nahi": "नहीं नही ना না नहीं nahin nhi nai",
    "mat": "मत করো-না",
    "bilkul": "बिल्कुल बिलकुल একদম",
    "kar": "कर करो कीजिए kardo karo কর করো করুন",
    "do": "दो दो। দাও দিন",
    "ke": "के को में का की ka ki ko mein का এর",
    "or": "या অথবা নাকি ya",
    "and": "और aur एवं আর ও এবং",
    "kuch": "कुछ কিছু",
    "aur": "अन्य অন্য",
    "more": "ज्यादा ज़्यादा বেশি zyada jyada",
    "1": "एक ek এক",
    "2": "দুই দুটো",
    "3": "तीन teen তিন",
    "4": "चार chaar char চার",
    "5": "पांच पाँच paanch पांच panch পাঁচ",
    "6": "छह chhe ছয়",
    "7": "सात saat সাত",
    "8": "आठ aath আট",
    "9": "नौ nau নয়",
    "10": "दस das দশ",
    "20": "बीस bees কুড়ি",
    "30": "तीस tees ত্রিশ",
    "40": "चालीस chaalis চল্লিশ",
    "50": "पचास pachas পঞ্চাশ",
    "sau": "सौ শত শো",
    "hazaar": "हजार हज़ार hazar হাজার",
    "": "है हैं हो होना होनी hai hain ho hona honi kya क्या कितना कितने मैं আমি কি কত হবে করে वाला",
}
_WORDS = {
    unicodedata.normalize("NFC", word): key
    for key, words in _GROUPS.items()
    for word in words.split()
}
_MARKERS = re.compile(
    r"\b(?:mujhe|muje|dikhao|chahiye|chahie|nahi|nahin|nhi|isko|ise|karo|kar|thoda|kam|andar|kya|ka|mat|hatao|nhi|nai|nahin|karna|kariye|nahi|bilkul|rupaye|bina|haan|sau|tak|hata|jodo|aur|kardo|dalo|batao|shakahari|moongfali)\b"
)
_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
_NEG = r"\b(?:nahi|mat|na|bina|not|never|don't|dont)\b"


def parse(raw: str, selected: str = "auto", previous: str = "en") -> Request:
    s = unicodedata.normalize("NFC", raw.casefold().strip())
    s = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in s)
    detected = (
        "bn"
        if re.search("[ঀ-৿]", s)
        else "hi"
        if re.search("[ऀ-ॿ]", s)
        else "hinglish"
        if _MARKERS.search(s)
        else ""
    )
    language = selected if selected != "auto" else detected or previous
    if not detected or s.rstrip(".!।") in {
        "नहीं",
        "nahi",
        "nahin",
        "না",
        "हाँ",
        "हां",
        "haan",
        "হ্যাঁ",
        "জি হ্যাঁ",
    }:
        return Request(s, language)
    s = s.strip(" ?!।.")
    s = re.sub(r"(?<!\d),|,(?!\d)", " ", s)
    s = re.sub(r"(?:नॉन|নন)[ -]+(?:वेज|ভেজ)", "nonveg", s)
    s = re.sub(r"(\d)(?=[^\d\s.,])", r"\1 ", s)
    s = " ".join(_WORDS.get(w, w) for w in s.split())
    s = " ".join(s.split())
    s = re.sub(r"\bdo (?=sau|hazaar|rupees|minutes)", "2 ", s)
    s = re.sub(
        r"\b(\d{1,2}) (sau|hazaar)\b",
        lambda m: str(int(m[1]) * (100 if m[2] == "sau" else 1000)),
        s,
    )
    s = re.sub(r"\b(\d{1,3}00) ([1-9]\d?)\b", lambda m: str(int(m[1]) + int(m[2])), s)
    s = re.sub(r"(\d+) minutes (?:ke )?(?:andar|tak)", r"within \1 minutes", s)
    s = re.sub(r"\b(?:thoda )?kam spicy\b", "less spicy", s)
    s = re.sub(r"\b(?:ke )?bina\b", "bina", s)
    s = re.sub(r"\b(?:meat|chicken|fish|non[ -]?veg) (?:bilkul )?nahi\b", "veg", s)
    s = re.sub(r"\b(?:no|bina) (?:meat|chicken|fish|non[ -]?veg)\b", "veg", s)
    s = re.sub(r"\b(?:ke |se )?allergy\b", "allergy", s)
    # Extract allergen exclusions before normalizing "bina spicy" so phrases like
    # "peanut bina spicy" never drop the allergen exclusion.
    exclude: list[str] = []

    def exclusion(match: re.Match[str]) -> str:
        exclude.extend(re.findall(r"\b(?:" + TAGS + r")\b", match[0]))
        return " "

    tag = r"(?:" + TAGS + r")"
    group = rf"{tag}(?: (?:and |or )?{tag})*"
    unknown_before_allergy = bool(
        re.search(
            rf"\b(?!(?:want|show|find|add|remove|order|cart|menu|veg|nonveg|jain|eggetarian|"
            rf"food|spicy|mild|kam|thoda|and|or|ke|bilkul|se|bina|no|without|avoid|{TAGS})\b)"
            rf"[a-z]+ {group} (?:ke )?(?:bilkul )?allergy\b",
            s,
        )
    )
    s = re.sub(
        rf"\b(?:{group} (?:ke )?(?:bilkul )?(?:nahi|bina|allergy)"
        rf"|(?:bina|no|without|avoid) {group})\b",
        exclusion,
        s,
    )
    s = re.sub(r"\b(?:spicy (?:bilkul )?nahi|bina spicy)\b", "mild", s)
    s = " ".join(s.split())
    restrictions = " ".join(t + "-free" for t in exclude)

    def result(text: str, problem: str = "") -> Request:
        return Request((text + " " + restrictions).strip(), language, problem)

    if (
        unknown_before_allergy
        or re.search(_NEG, s)
        or ("allergy" in s and not exclude)
        or (exclude and re.search(r"\b(?:and|or)\b", s))
    ):
        problem = (
            "clarify" if re.search(r"\b(add|kar|remove|order|clear|checkout)\b", s) else "allergen"
        )
        return result("clarify", problem)
    amounts = re.findall(rf"(?:₹\s*{_AMOUNT}|{_AMOUNT} (?:rupees|ke andar|tak))", s)
    if (
        len(amounts) > 1
        or re.search(r"\b(?:sau|hazaar)\b|\d (?:or |\d)\d*|(?:₹|-)\s*-|\d[,\.]\d*[,\.]\d*\.", s)
        or any(not re.fullmatch(_AMOUNT, n) for n in re.findall(r"\d[\d.,]*", s))
    ):
        return result(
            "clarify", "budget" if amounts or re.search("₹|rupees|budget|andar", s) else "clarify"
        )
    s = re.sub(rf"₹?\s*({_AMOUNT}) (?:rupees )?se kam\b", r" under ₹\1", s)
    s = re.sub(rf"₹?\s*({_AMOUNT}) (?:rupees )?(?:ke )?(?:andar|tak)\b", r" within ₹\1", s)
    s = re.sub(rf"({_AMOUNT}) rupees\b", r"₹\1", s)
    if re.search(r"\b(?:andar|tak|rupees|budget)\b|₹", s) and not re.search(r"₹\s*\d|budget \d", s):
        return result("clarify", "budget")
    if re.search(r"\b(?:or|kuch|aur)\b", s) or ("remove" in s and "add" in s):
        return result("clarify", "replacement" if "remove" in s else "clarify")
    s = re.sub(r"\b(?:ke|bilkul)\b", "", s)
    s = " ".join(s.split())
    if re.fullmatch(r"it (?:do|[1-9]\d*) kar(?: do)?", s):
        n = s.split()[1]
        return result("make it " + ("2" if n == "do" else n))
    if re.fullmatch(r"(?:order (?:place )?kar(?: do)?|order do|checkout|order place)", s):
        return result("checkout")
    if "status" in s and "order" in s:
        return result("track order " + s)
    if re.fullmatch(r"(?:cart clear|clear cart) kar(?: do)?", s):
        return result("clear cart")
    s = re.sub(r"\b(?:kar|do)$", "", s).strip()
    s = re.sub(r"\bkar$", "", s).strip()
    if s in {"cart", "show cart", "cart show", "total", "order show", "order total"}:
        return result("view cart")
    if re.search(r"\b(?:add|remove)\b", s):
        command = "add" if "add" in s else "remove"
        target = re.sub(r"\b(?:add|remove|cart|want)\b", "", s).strip()
        if not re.fullmatch(
            r"(?:\d+ )?(?:it|first|second|third|d\d{4}|[a-z]+(?: [a-z]+)*)", target
        ):
            return result("clarify", "clarify")
        return result(command + " " + target)
    if re.search(r"[ऀ-ॿঀ-৿]", s):
        return result(s, "clarify")
    return result("show " + s)
