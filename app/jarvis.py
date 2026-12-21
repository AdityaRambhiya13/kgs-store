# ============================================================
# jarvis.py — Bilingual (Hindi / Hinglish / English) Admin SuperBot Engine
# ============================================================
# Understands natural voice or typed commands in English, Hinglish,
# and Devanagari Hindi — with zero required API keys and optional
# Gemini API enhancement when GEMINI_API_KEY is configured.
#
# Supports:
#   - Live price / MRP increase, decrease, set (fixed ₹ or %)
#   - Stock toggles (in stock / out of stock)
#   - Visibility toggles (show / hide)
#   - Newly launched flag
#   - Lookup / price check queries
#   - Conversational validation loop:
#       * undo / wrong / galat hai -> reverts last batch immediately
#       * not this one / ye wala nahi -> reverts & offers alternatives
#       * number 2 / dusra wala -> applies pending command to option #2
#       * confirm / haan / pakka -> executes safety-paused batch
#       * ok / badhiya / thanks -> acknowledges cleanly
# ============================================================

import json
import os
import re
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

import requests


# ── Devanagari digit & number normalization ────────────────────

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_WORD_NUMBERS: Dict[str, float] = {
    # English
    "half": 0.5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "twentyfive": 25, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
    # Hinglish
    "aadha": 0.5, "adha": 0.5, "dedh": 1.5, "dhai": 2.5,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4,
    "panch": 5, "paanch": 5, "chhe": 6, "che": 6, "chhah": 6,
    "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9,
    "das": 10, "gyarah": 11, "barah": 12, "pandrah": 15,
    "bees": 20, "bis": 20, "pachis": 25, "pachchis": 25,
    "tees": 30, "tis": 30, "chalis": 40, "pachas": 50, "sau": 100,
    # Devanagari
    "आधा": 0.5, "डेढ़": 1.5, "ढाई": 2.5,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5,
    "छह": 6, "छे": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "पंद्रह": 15, "पन्द्रह": 15, "बीस": 20, "पच्चीस": 25,
    "तीस": 30, "चालीस": 40, "पचास": 50, "सौ": 100,
}

# ── Hindi / Hinglish Grocery & Brand Synonyms → English Search Terms ──

_PRODUCT_SYNONYMS: Dict[str, str] = {
    # Devanagari grocery words
    "दूध": "milk", "दही": "curd", "मक्खन": "butter", "बटर": "butter",
    "पनीर": "paneer", "चीज़": "cheese", "चीज": "cheese", "घी": "ghee",
    "चीनी": "sugar", "शक्कर": "sugar", "गुड़": "jaggery", "नमक": "salt",
    "चावल": "rice", "आटा": "atta", "मैदा": "maida", "बेसन": "besan",
    "सूजी": "rava", "रवा": "rava", "पोहा": "poha", "दाल": "dal",
    "चना": "chana", "राजमा": "rajma", "मूंग": "moong", "तुअर": "toor",
    "उड़द": "urad", "मसूर": "masoor", "तेल": "oil", "साबुदाना": "sabudana",
    "हल्दी": "haldi", "मिर्च": "chilli", "धनिया": "coriander", "जीरा": "jeera",
    "राई": "mustard", "काली": "black", "गरम": "garam", "मसाला": "masala",
    "चाय": "tea", "कॉफी": "coffee", "शहद": "honey",
    "साबुन": "soap", "शैम्पू": "shampoo", "टूथपेस्ट": "toothpaste",
    "मंजन": "toothpaste", "सर्फ": "surf", "डिटर्जेंट": "detergent",
    "ब्रेड": "bread", "बिस्कुट": "biscuit", "नमकीन": "namkeen",
    "चिप्स": "chips", "चॉकलेट": "chocolate", "मैगी": "maggi",
    "नूडल्स": "noodles", "पास्ता": "pasta", "सॉस": "sauce",
    "केचप": "ketchup", "जूस": "juice", "कोल्ड": "cold", "ड्रिंक": "drink",
    "पानी": "water", "तेज़": "hot", "अगरबत्ती": "agarbatti", "धूप": "dhoop",
    "कपूर": "camphor", "पूजा": "pooja", "पापड़": "papad", "अचार": "pickle",
    "सेव": "sev", "मखाना": "makhana", "काजू": "cashew", "बादाम": "almond",
    "किशमिश": "raisin", "पिस्ता": "pista", "अखरोट": "walnut", "मेवा": "dry fruits",
    # Devanagari popular Indian brands
    "अमूल": "amul", "टाटा": "tata", "पार्ले": "parle", "ब्रिटानिया": "britannia",
    "आशीर्वाद": "aashirvaad", "फॉर्च्यून": "fortune", "मदर": "mother",
    "डेयरी": "dairy", "डाबर": "dabur", "कोलगेट": "colgate", "लक्स": "lux",
    "डिटॉल": "dettol", "डिटोल": "dettol", "डव": "dove", "लाइफबॉय": "lifebuoy",
    "हल्दीराम": "haldiram", "चितळे": "chitale", "चितले": "chitale",
    "एवरेस्ट": "everest", "सफोला": "saffola", "लेस": "lays", "कुरकुरे": "kurkure",
    "ओरियो": "oreo", "बोरबॉन": "bourbon", "गुड": "good", "डे": "day",
    "डेरी": "dairy", "मिल्क": "milk", "कैडबरी": "cadbury", "नेस्कैफे": "nescafe",
    "ब्रू": "bru", "एरियल": "ariel", "टाइड": "tide", "रिन": "rin",
    "विम": "vim", "हार्पिक": "harpic", "कोक": "coke", "कोका": "coca",
    "पेप्सी": "pepsi", "स्प्राइट": "sprite", "थम्स": "thums", "अप": "up",
    "फ्रूटी": "frooti", "माजा": "maaza", "हॉर्लिक्स": "horlicks",
    "बॉर्नविटा": "bournvita", "पतंजलि": "patanjali", "चिंग्स": "chings",
    "हिमालया": "himalaya", "क्लीनिक": "clinic", "प्लस": "plus",
    "क्लोजअप": "closeup", "कंफर्ट": "comfort", "लिज्जत": "lijjat",
    "इंडिया": "india", "गेट": "gate", "दावत": "daawat", "कोहिनूर": "kohinoor",
    "गोदरेज": "godrej", "सिनथोल": "cinthol", "मैरी": "marie", "गोल्ड": "gold",
    # Hinglish grocery words
    "doodh": "milk", "dudh": "milk", "dahi": "curd", "makkhan": "butter",
    "makhan": "butter", "cheeni": "sugar", "chini": "sugar", "shakkar": "sugar",
    "namak": "salt", "chawal": "rice", "chaval": "rice", "aata": "atta",
    "gehu": "wheat", "gehun": "wheat", "tel": "oil", "chai": "tea",
    "sabun": "soap", "shampu": "shampoo", "manjan": "toothpaste",
    "biskit": "biscuit", "biscut": "biscuit", "biskut": "biscuit",
    "namkin": "namkeen", "mirchi": "chilli", "mirch": "chilli",
    "dhaniya": "coriander", "kaju": "cashew", "badam": "almond",
    "kishmish": "raisin", "akhrot": "walnut", "gud": "jaggery",
    "daal": "dal", "meggie": "maggi", "maggie": "maggi", "megi": "maggi",
    "detol": "dettol", "kolgate": "colgate", "parley": "parle",
    "amool": "amul", "tatta": "tata", "ashirwad": "aashirvaad",
    "ashirvaad": "aashirvaad", "saffola": "saffola", "safola": "saffola",
    "chings": "chings", "chintale": "chitale",
}

# Category aliases (English + Hinglish + Devanagari)
_CATEGORY_ALIASES: Dict[str, str] = {
    "dairy": "Dairy & Bread", "dairy and bread": "Dairy & Bread", "bread": "Dairy & Bread",
    "milk products": "Dairy & Bread", "डेयरी": "Dairy & Bread",
    "atta": "Atta, Rice & Dal", "grains": "Atta, Rice & Dal", "staples": "Atta, Rice & Dal",
    "masala": "Masala & Dry Fruits", "spices": "Masala & Dry Fruits", "dry fruits": "Masala & Dry Fruits",
    "dryfruit": "Masala & Dry Fruits", "dryfruits": "Masala & Dry Fruits", "मसाला": "Masala & Dry Fruits",
    "snacks": "Snacks & Munchies", "munchies": "Snacks & Munchies", "namkeen": "Snacks & Munchies",
    "sweet": "Sweet Tooth", "sweets": "Sweet Tooth", "sweet tooth": "Sweet Tooth",
    "chocolates": "Sweet Tooth", "chocolate": "Sweet Tooth", "mithai": "Sweet Tooth",
    "cleaning": "Cleaning Essentials", "detergents": "Cleaning Essentials", "safai": "Cleaning Essentials",
    "instant": "Instant & Frozen Food", "frozen": "Instant & Frozen Food", "noodles": "Instant & Frozen Food",
    "personal care": "Personal Care", "cosmetics": "Personal Care",
    "cold drinks": "Cold Drinks & Juices", "cold drink": "Cold Drinks & Juices",
    "beverages": "Cold Drinks & Juices", "drinks": "Cold Drinks & Juices", "juices": "Cold Drinks & Juices",
    "wellness": "Wellness", "health": "Wellness", "medicine": "Wellness",
    "tea and coffee": "Tea, Coffee & Health Drinks", "health drinks": "Tea, Coffee & Health Drinks",
    "home": "Home & Lifestyle", "lifestyle": "Home & Lifestyle",
    "pooja": "Pooja Needs", "puja": "Pooja Needs", "पूजा": "Pooja Needs",
    "misc": "Miscellaneous", "miscellaneous": "Miscellaneous",
}

# Stopwords / filler words to remove when extracting the product query
_FILLER_WORDS = {
    # English
    "hey", "hi", "hello", "jarvis", "superbot", "bot", "please", "pls", "can", "you",
    "could", "would", "the", "a", "an", "of", "for", "on", "in", "at", "to", "by", "from",
    "with", "and", "or", "is", "are", "was", "make", "set", "change", "update", "modify",
    "increase", "raise", "hike", "up", "bump", "add", "plus", "decrease", "reduce", "lower",
    "drop", "cut", "minus", "discount", "off", "less", "price", "prices", "rate", "rates",
    "cost", "mrp", "rupee", "rupees", "rs", "inr", "percent", "percentage", "pct",
    "mark", "put", "turn", "switch", "show", "hide", "tell", "me", "what", "check", "find",
    "search", "lookup", "list", "all", "every", "each", "product", "products", "item", "items",
    "out", "stock", "available", "unavailable", "sold", "visible", "hidden", "invisible",
    "newly", "launched", "new", "as", "into", "now", "just", "quickly", "currently",
    # Hinglish
    "bhai", "bhaiya", "yaar", "arey", "arre", "suno", "zara", "jara", "thoda", "ka", "ki",
    "ke", "ko", "se", "me", "mein", "par", "pe", "pe", "kar", "karo", "kardo", "kijiye",
    "kr", "krdo", "kro", "do", "de", "dena", "dijiye", "banao", "bana", "rakho", "rakh",
    "badha", "badhao", "badhana", "bada", "badao", "bda", "bdao", "badho", "uppar", "upar",
    "mehnga", "mehenga", "mahnga", "zyada", "jyada", "jyaada", "kam", "kum", "ghata",
    "ghatao", "ghatana", "gira", "sasta", "niche", "neeche", "daam", "dam", "bhav", "bhaav",
    "keemat", "kimat", "paisa", "paise", "rupaye", "rupaiye", "rupya", "rupay", "rupiye",
    "pratishat", "sab", "sabhi", "saare", "sare", "pura", "pure", "poora", "poore",
    "band", "hatao", "hata", "chupa", "chupao", "chhupa", "chhupao", "dikhao", "dikha",
    "batao", "bata", "kya", "hai", "hain", "kitna", "kitne", "kitni", "khatam", "khtam",
    "wapas", "vao", "lao", "laao", "le", "chalu", "on", "ho", "gaya", "gayi", "gay",
    "wala", "wali", "wale", "ek", "ye", "yeh", "wo", "woh", "iska", "iski", "iske",
    "unka", "unki", "unke", "ab", "abhi", "please", "plz",
    # Devanagari fillers
    "जार्विस", "बॉट", "भाई", "सुनो", "ज़रा", "जरा", "का", "की", "के", "को", "से", "में",
    "पर", "कर", "करो", "करदो", "कीजिए", "दो", "देना", "दीजिए", "रखो", "रख", "सेट",
    "बढ़ा", "बढ़ाओ", "बढ़ाना", "बढा", "बढाओ", "ज्यादा", "ज़्यादा", "महंगा", "महँगा",
    "कम", "घटा", "घटाओ", "घटाना", "सस्ता", "नीचे", "दाम", "भाव", "कीमत", "प्राइस",
    "रेट", "एमआरपी", "रुपये", "रुपए", "रुपया", "रुपैया", "पैसे", "प्रतिशत", "परसेंट",
    "सब", "सभी", "सारे", "पूरा", "पूरे", "बंद", "हटाओ", "छुपाओ", "छुपा", "दिखाओ",
    "दिखा", "बताओ", "बता", "क्या", "है", "हैं", "कितना", "कितने", "कितनी", "खत्म",
    "वापस", "लाओ", "चालू", "ऑन", "ऑफ", "आउट", "ऑफ", "स्टॉक", "में", "उपलब्ध",
    " वाला", "वाला", "वाली", "वाले", "यह", "ये", "वो", "वह", "अब", "अभी",
}

# Conversational control intents
_UNDO_PATTERNS = [
    r"\b(undo|revert|rollback|take\s+it\s+back|undo\s+that|undo\s+last|cancel\s+that|cancel\s+last)\b",
    r"\b(galat(\s+hai)?|galt|wapas(\s+karo|\s+le\s+lo|\s+kro|\s+kardo)?|pehle\s+jaisa|pahle\s+jaisa|pichla\s+hatao|ruko|mat\s+karo|cancel|wrong)\b",
    r"\b(no|nope|nah|nahi|nahin|na)\b\s*$",
    r"(गलत(\s*है)?|वापस(\s*करो)?|पहले\s*जैसा|रुको|मत\s*करो|कैंसल|रद्द|पिछला\s*हटाओ)",
]

_NOT_THIS_PATTERNS = [
    r"\b(not\s+this(\s+one)?|wrong\s+(product|item|one)|different\s+(one|product|item)|other\s+one|not\s+that(\s+one)?)\b",
    r"\b(ye\s+wala\s+nahi|yeh\s+wala\s+nahi|ye\s+nahi|yeh\s+nahi|wo\s+wala\s+nahi|alag\s+wala|galat\s+product|galat\s+item|nahi\s+dusra|nahi\s+doosra)\b",
    r"(ये\s*वाला\s*नहीं|यह\s*वाला\s*नहीं|ये\s*नहीं|यह\s*नहीं|वो\s*नहीं|अलग\s*वाला|गलत\s*प्रोडक्ट|नहीं\s*दूसरा)",
]

_CONFIRM_PATTERNS = [
    r"^\s*(?:(?:yes|yep|yeah|confirm|confirmed|apply|do\s+it|go\s+ahead|proceed|ok|okay|sure|fine|correct|right|approved|haan|han|ha|hanji|ji|kar\s+do|kardo|krdo|karo|thik\s+hai|theek\s+hai|sahi\s+hai|pakka|bilkul|chalega|done)[\s,!.?]*)+$",
    r"^\s*(?:(?:हाँ|हां|हा|जी|कर\s*दो|करदो|ठीक\s*है|सही\s*है|पक्का|बिल्कुल|चलेगा)[\s,।!.?]*)+$",
]

_ACK_PATTERNS = [
    r"^\s*(good|great|awesome|perfect|nice|thanks|thank\s+you|cool|sweet|lovely|shabash|badhiya|badiya|achha|accha|mast|bahut\s+badhiya|well\s+done)\b[!. ]*$",
    r"^\s*(अच्छा|बढ़िया|शाबाश|बहुत\s*बढ़िया|धन्यवाद|शुक्रिया|मस्त)[!।. ]*$",
]

_ORDINALS: Dict[str, int] = {
    "1": 1, "first": 1, "1st": 1, "one": 1, "pehla": 1, "pahla": 1, "pehli": 1, "पहला": 1, "पहली": 1,
    "2": 2, "second": 2, "2nd": 2, "two": 2, "dusra": 2, "doosra": 2, "dusri": 2, "दूसरा": 2, "दूसरी": 2,
    "3": 3, "third": 3, "3rd": 3, "three": 3, "teesra": 3, "tisra": 3, "teesri": 3, "तीसरा": 3, "तीसरी": 3,
    "4": 4, "fourth": 4, "4th": 4, "four": 4, "chautha": 4, "chothi": 4, "चौथा": 4,
    "5": 5, "fifth": 5, "5th": 5, "five": 5, "paanchva": 5, "panchva": 5, "पांचवा": 5, "पाँचवाँ": 5,
    "6": 6, "sixth": 6, "6th": 6, "chatha": 6, "छठा": 6,
}

# Safety thresholds
MAX_AUTO_APPLY_COUNT = 12
MAX_AUTO_APPLY_PCT_JUMP = 50.0


def detect_language(text: str) -> str:
    """Detect whether command is Devanagari Hindi, Hinglish, or English."""
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    hinglish_markers = {
        "ka", "ki", "ke", "ko", "karo", "kardo", "krdo", "badha", "badhao", "kam", "ghata",
        "daam", "dam", "bhav", "rupaye", "rupya", "sab", "sabhi", "saare", "galat", "nahi",
        "haan", "han", "theek", "thik", "sahi", "badhiya", "dusra", "doosra", "pehla", "teesra",
        "wapas", "dikhao", "chupa", "batao", "mehnga", "sasta", "khatam", "rakho", "wala",
    }
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words & hinglish_markers:
        return "hinglish"
    return "en"


def _normalize_text(raw: str) -> str:
    """Normalize digits, symbols, and whitespace."""
    text = raw.translate(_DEVANAGARI_DIGITS).strip()
    text = text.replace("₹", " rs ").replace("%", " % ").replace("％", " % ")
    text = text.replace("प्रतिशत", " % ").replace("परसेंट", " % ").replace("percent", " % ").replace("pct", " % ")
    text = re.sub(r"[।,;:!?\"'()]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_selection_index(text: str) -> Optional[int]:
    """Check if the owner is selecting a numbered option ('number 2', 'dusra wala', '2', etc.)."""
    t = _normalize_text(text).lower().strip()
    # Direct bare digit / ordinal
    m = re.match(r"^(?:option|number|no|num|item|wala|नंबर|ऑप्शन)?\s*(\d+)(?:\s*(?:wala|wali|number|num|no|वाला|वाली))?$", t)
    if m:
        idx = int(m.group(1))
        if 1 <= idx <= 10:
            return idx
    tokens = t.split()
    if len(tokens) <= 3:
        for tok in tokens:
            if tok in _ORDINALS and tok not in ("one", "two", "three", "four", "five"):
                return _ORDINALS[tok]
            if tok in ("one", "two", "three", "four", "five") and len(tokens) == 1:
                return _ORDINALS[tok]
    m2 = re.search(r"\b(?:pick|choose|select|option|number|no\.?)\s*(\d+)\b", t)
    if m2:
        idx = int(m2.group(1))
        if 1 <= idx <= 10:
            return idx
    return None


def _matches_any(text: str, patterns: List[str]) -> bool:
    tl = text.lower().strip()
    return any(re.search(p, tl, re.IGNORECASE) for p in patterns)


def _extract_unit(text: str) -> Tuple[Optional[str], str]:
    """Extract pack size / unit filter like 500g, 1kg, 200ml, 1L, 100 gm."""
    pattern = r"\b(\d+(?:\.\d+)?)\s*(kgs?|grams?|gms?|gm|g|ltrs?|litres?|liters?|ltr|l|ml|pcs?|pieces?)\b"
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return None, text
    qty = m.group(1)
    u = m.group(2).lower()
    if u.startswith("kg"):
        norm_unit = f"{qty}kg"
    elif u.startswith("g"):
        norm_unit = f"{qty}g"
    elif u == "ml":
        norm_unit = f"{qty}ml"
    elif u.startswith("l"):
        norm_unit = f"{qty}l"
    else:
        norm_unit = f"{qty}pc"
    cleaned = text[:m.start()] + " " + text[m.end():]
    return norm_unit, re.sub(r"\s+", " ", cleaned).strip()


def _unit_matches_product(unit_filter: str, product: dict) -> bool:
    """Flexible comparison between extracted unit (e.g. '500g', '1l') and product name/unit."""
    if not unit_filter:
        return True
    p_unit = str(product.get("unit") or "").lower().replace(" ", "")
    p_name = str(product.get("name") or "").lower().replace(" ", "")
    # Canonicalize numeric + unit
    uf_m = re.match(r"^(\d+(?:\.\d+)?)([a-z]+)$", unit_filter.lower())
    if not uf_m:
        return unit_filter in p_unit or unit_filter in p_name
    qty, ut = uf_m.group(1), uf_m.group(2)
    try:
        qty_val = float(qty)
        qty_str = str(int(qty_val)) if qty_val.is_integer() else str(qty_val)
    except ValueError:
        qty_str = qty

    variants = {f"{qty_str}{ut}"}
    if ut == "g":
        variants.update({f"{qty_str}gm", f"{qty_str}gms", f"{qty_str}gram", f"{qty_str}grams"})
        if qty_val >= 1000 and qty_val % 1000 == 0:
            kg = int(qty_val // 1000)
            variants.update({f"{kg}kg", f"{kg}kgs"})
    elif ut == "kg":
        variants.update({f"{qty_str}kgs", f"{int(qty_val * 1000)}g", f"{int(qty_val * 1000)}gm"})
    elif ut == "l":
        variants.update({f"{qty_str}ltr", f"{qty_str}litre", f"{qty_str}liter", f"{int(qty_val * 1000)}ml"})
    elif ut == "ml":
        if qty_val >= 1000 and qty_val % 1000 == 0:
            lit = int(qty_val // 1000)
            variants.update({f"{lit}l", f"{lit}ltr"})
    elif ut == "pc":
        variants.update({f"{qty_str}pcs", f"{qty_str}piece", f"{qty_str}pieces"})

    hay = f"{p_unit} {p_name}"
    for v in variants:
        if re.search(rf"(?<![0-9.]){re.escape(v)}(?![a-z])", hay):
            return True
    return False


def _extract_numeric_value(text_without_unit: str) -> Tuple[Optional[float], bool, str]:
    """Extract numeric change amount and whether it is a percentage."""
    tl = text_without_unit.lower()
    # Check numeric + % first
    m_pct = re.search(r"([+-]?\d+(?:\.\d+)?)\s*%", tl)
    if m_pct:
        val = float(m_pct.group(1))
        cleaned = tl[:m_pct.start()] + " " + tl[m_pct.end():]
        return val, True, re.sub(r"\s+", " ", cleaned).strip()

    # Check bare numeric value (prefer value near action/currency keywords if multiple exist)
    nums = list(re.finditer(r"(?<![a-z0-9])(\d+(?:\.\d+)?)(?![a-z0-9])", tl))
    if nums:
        # Pick the last standalone number if multiple (usually "parle g 10 ka price 12 karo" -> 12)
        m = nums[-1]
        val = float(m.group(1))
        cleaned = tl[:m.start()] + " " + tl[m.end():]
        return val, False, re.sub(r"\s+", " ", cleaned).strip()

    # Fallback: Hindi/English word numbers ("paanch rupaye badha do", "das percent")
    is_pct = "%" in tl
    tokens = tl.split()
    for i in range(len(tokens) - 1, -1, -1):
        tok = tokens[i]
        if tok in _WORD_NUMBERS:
            # Avoid turning "ek" into a price change when it's just "ek product" unless near currency/%
            val = float(_WORD_NUMBERS[tok])
            del tokens[i]
            return val, is_pct, " ".join(tokens)

    return None, is_pct, tl


def _translate_and_clean_query(raw_text: str) -> str:
    """Translate Hindi/Hinglish product words to English & strip command fillers."""
    tokens = raw_text.lower().split()
    out = []
    for tok in tokens:
        if tok in _FILLER_WORDS or tok == "%":
            continue
        if tok in _PRODUCT_SYNONYMS:
            mapped = _PRODUCT_SYNONYMS[tok]
            if mapped not in _FILLER_WORDS:
                out.append(mapped)
        elif re.match(r"^[a-z0-9&-]+$", tok):
            out.append(tok)
        elif re.search(r"[\u0900-\u097F]", tok):
            # Keep unknown Devanagari token only if not filler
            out.append(tok)
    return " ".join(out).strip()


def _detect_field(text: str) -> str:
    """Determine whether the command targets 'price', 'mrp', or 'both'."""
    tl = text.lower()
    has_mrp = bool(re.search(r"\b(mrp|एमआरपी)\b", tl))
    has_price = bool(re.search(r"\b(price|prices|rate|rates|daam|dam|bhav|bhaav|keemat|kimat|दाम|भाव|कीमत|प्राइस|रेट)\b", tl))
    has_both = bool(re.search(r"\b(both|dono|दोनों)\b", tl))
    if (has_mrp and has_price) or (has_mrp and has_both):
        return "both"
    if has_mrp:
        return "mrp"
    return "price"


def _detect_operation(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (intent_type, op) for price/stock/visibility/lookup commands."""
    tl = text.lower()

    # Stock toggles
    if re.search(r"\b(out\s+of\s+stock|stock\s+out|stock\s+khatam|khatam|sold\s+out|unavailable|no\s+stock|stock\s+off)\b", tl) or "स्टॉक खत्म" in tl or "आउट ऑफ स्टॉक" in tl or "उपलब्ध नहीं" in tl:
        return "set_stock", "out"
    if re.search(r"\b(in\s+stock|back\s+in\s+stock|restock|available|stock\s+on|stock\s+me\s+lao|wapas\s+stock)\b", tl) or "स्टॉक में" in tl or "इन स्टॉक" in tl or "उपलब्ध" in tl:
        return "set_stock", "in"

    # Visibility toggles
    if re.search(r"\b(hide|hidden|invisible|chupa|chupao|chhupa|chhupao|band\s+karo|hatao|disable)\b", tl) or any(w in tl for w in ("छुपा", "हाइड", "बंद करो", "हटाओ")):
        return "set_visibility", "hide"
    if re.search(r"\b(unhide|visible|show\s+on\s+store|make\s+visible|dikhao|chalu\s+karo|enable)\b", tl) or any(w in tl for w in ("दिखा", "चालू करो", "विजिबल")):
        # Note: "show amul butter" without price/visible might be a lookup, handle below
        if re.search(r"\b(visible|unhide|enable|chalu|on\s+store)\b", tl) or "चालू" in tl:
            return "set_visibility", "show"

    # Newly launched
    if re.search(r"\b(newly\s+launched|mark\s+.*new|new\s+launch)\b", tl):
        if re.search(r"\b(remove|unmark|not\s+new|off|hatao)\b", tl):
            return "set_new", "off"
        return "set_new", "on"

    # Price Increase
    if re.search(r"\b(increase|raise|hike|bump|plus|add|up|badha|badhao|badhana|bada|badao|bda|bdao|badho|mehnga|mehenga|mahnga|zyada|jyada|jyaada|upar|uppar)\b", tl) or any(w in tl for w in ("बढ़ा", "बढा", "ज़्यादा", "ज्यादा", "महंगा", "महँगा")):
        return "price_change", "increase"

    # Price Decrease
    if re.search(r"\b(decrease|reduce|lower|drop|cut|minus|discount|off|less|kam|kum|ghata|ghatao|ghatana|gira|sasta|niche|neeche)\b", tl) or any(w in tl for w in ("कम", "घटा", "सस्ता", "गिरा", "डिस्काउंट")):
        return "price_change", "decrease"

    # Lookup / price inquiry (check BEFORE generic "set" to catch "price kya hai")
    if re.search(r"\b(what|kya|kitna|kitne|kitni|check|lookup|find|search|batao|bata|show|dikhao|tell)\b", tl) or any(w in tl for w in ("क्या है", "कितना", "कितने", "बताओ", "दिखाओ")):
        if not re.search(r"\d", tl):
            return "lookup", "info"

    # Price Set (explicit "set to", "kar do", "rakho", "change to", "make X 50")
    if re.search(r"\b(set|change|update|make|modify|kar\s+do|kardo|krdo|rakho|rakh|banao|bana)\b", tl) or any(w in tl for w in ("कर दो", "करदो", "रखो", "सेट")):
        return "price_change", "set"

    return None, None


def _detect_scope_all(text: str) -> bool:
    tl = text.lower()
    return bool(re.search(r"\b(all|every|each|sab|sabhi|saare|sare|pura|pure|poora|poore|category)\b", tl)) or any(w in tl for w in ("सभी", "सब", "सारे", "पूरे"))


def _detect_category(query_text: str, raw_text: str, official_categories: List[str]) -> Optional[str]:
    """Match category alias or official category name."""
    tl_raw = raw_text.lower()
    tl_q = query_text.lower()

    # Exact official category name match first
    for cat in official_categories:
        cat_l = cat.lower()
        if cat_l in tl_raw or (tl_q and tl_q == cat_l):
            return cat

    # Alias match (longer phrases first)
    for alias in sorted(_CATEGORY_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", tl_q) or (
            re.search(r"[\u0900-\u097F]", alias) and alias in tl_raw
        ):
            # Only treat as category if query is essentially that alias or user said "all/sab"
            if _detect_scope_all(raw_text) or tl_q.strip() == alias or alias in ("dairy", "snacks", "sweet tooth", "cleaning", "personal care", "cold drinks", "beverages", "pooja", "wellness", "masala"):
                return _CATEGORY_ALIASES[alias]
    return None


def _score_product(query: str, product: dict, unit_filter: Optional[str]) -> float:
    """Compute relevance score (0–150) for matching a product against a search query."""
    name = str(product.get("name") or "").lower().strip()
    base = str(product.get("base_name") or "").lower().strip()
    cat = str(product.get("category") or "").lower().strip()
    sub = str(product.get("sub_category") or "").lower().strip()
    haystack = f"{name} {base} {sub} {cat}"
    hay_words = re.findall(r"[a-z0-9]+", haystack)
    name_words = re.findall(r"[a-z0-9]+", name)

    score = 0.0
    if unit_filter and _unit_matches_product(unit_filter, product):
        score += 35.0
    elif unit_filter:
        # Penalize wrong pack size heavily when user specified a size!
        score -= 40.0

    if not query:
        return score

    q_words = [w for w in re.findall(r"[a-z0-9\u0900-\u097F]+", query.lower()) if w]
    if not q_words:
        return score

    # Exact substring match on product name / base name
    if query.lower() == name or query.lower() == base:
        score += 95.0
    elif query.lower() in name:
        score += 65.0
    elif query.lower() in base:
        score += 55.0
    elif query.lower() in sub:
        score += 35.0

    matched_tokens = 0
    for qw in q_words:
        if qw in name_words:
            score += 22.0
            matched_tokens += 1
        elif qw in hay_words:
            score += 14.0
            matched_tokens += 1
        elif any(hw.startswith(qw) or qw.startswith(hw) for hw in name_words if len(qw) >= 3 and len(hw) >= 3):
            score += 12.0
            matched_tokens += 1
        elif qw in name:
            score += 10.0
            matched_tokens += 1
        else:
            # Fuzzy word match for voice transcription typos (e.g. "amul" vs "amol", "maggi" vs "magi")
            best_ratio = 0.0
            for hw in name_words:
                if abs(len(hw) - len(qw)) <= 2 and len(qw) >= 3:
                    r = SequenceMatcher(None, qw, hw).ratio()
                    if r > best_ratio:
                        best_ratio = r
            if best_ratio >= 0.78:
                score += best_ratio * 16.0
                matched_tokens += 1
            elif best_ratio >= 0.65:
                score += best_ratio * 6.0

    # All-words match bonus
    if q_words and matched_tokens == len(q_words):
        score += 25.0
    elif q_words and matched_tokens == 0:
        return -10.0

    # Full-string similarity tiebreaker
    sim = SequenceMatcher(None, query.lower(), name).ratio()
    score += sim * 15.0

    return score


def _find_matching_products(
    products: List[dict],
    query: str,
    unit_filter: Optional[str],
    category_filter: Optional[str],
    scope_all: bool,
) -> Tuple[List[dict], List[dict]]:
    """Return (primary_matches, alternative_matches)."""
    pool = products
    if category_filter:
        cat_matches = [p for p in products if str(p.get("category") or "").lower() == category_filter.lower()]
        if cat_matches:
            pool = cat_matches

    # If user said "all dairy" with no extra product query
    if category_filter and (not query or query.lower() in ("dairy", "snacks", "sweet", "sweets", "cleaning", "personal", "care", "cold", "drinks", "juice", "juices", "pooja", "puja", "wellness", "masala", "home", "lifestyle", "instant", "frozen", "atta", "misc", "miscellaneous")):
        filtered = [p for p in pool if _unit_matches_product(unit_filter, p)] if unit_filter else pool
        return filtered, []

    if not query and not unit_filter:
        return [], []

    scored: List[Tuple[float, dict]] = []
    for p in pool:
        s = _score_product(query, p, unit_filter)
        if s >= 20.0:
            scored.append((s, p))

    scored.sort(key=lambda x: (-x[0], float(x[1].get("price") or 0)))

    if not scored:
        return [], []

    if scope_all:
        # Take all reasonably strong matches
        top_score = scored[0][0]
        threshold = max(32.0, top_score * 0.55)
        primary = [p for s, p in scored if s >= threshold]
        return primary, []

    # Single target mode: pick #1 best match & attach up to 5 alternatives
    primary = [scored[0][1]]
    alternatives = [p for _, p in scored[1:6]]
    return primary, alternatives


def _optional_gemini_parse(command_text: str, categories: List[str]) -> Optional[dict]:
    """Optional Gemini REST API parser when GEMINI_API_KEY is set. Falls back gracefully if unset or failed."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        prompt = (
            "You are the command parser for an Indian grocery store admin panel (KGS).\n"
            "Parse the owner's voice/text command (English, Hinglish, or Hindi) into STRICT JSON only:\n"
            "{\n"
            '  "intent": "price_change" | "set_stock" | "set_visibility" | "set_new" | "lookup" | "undo" | "not_this" | "confirm" | "ack",\n'
            '  "op": "increase" | "decrease" | "set" | "in" | "out" | "show" | "hide" | "on" | "off" | "info" | null,\n'
            '  "field": "price" | "mrp" | "both" | null,\n'
            '  "value": number | null,\n'
            '  "is_percent": boolean,\n'
            '  "target_query": string (English product name/brand/keyword translated from Hindi if needed),\n'
            '  "unit_filter": string | null (e.g. "500g", "1kg", "200ml", "1l"),\n'
            '  "category_filter": string | null (exact match from categories list if targeting a whole category),\n'
            '  "scope_all": boolean\n'
            "}\n"
            f"Available categories: {json.dumps(categories)}\n"
            f"Command: {command_text}"
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
        resp = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
            },
            timeout=6,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        txt = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(txt)
        return parsed if isinstance(parsed, dict) and parsed.get("intent") else None
    except Exception:
        return None


def parse_command(command_text: str, official_categories: Optional[List[str]] = None) -> dict:
    """Parse a raw Hindi / Hinglish / English command into a structured intent dictionary."""
    raw = (command_text or "").strip()
    lang = detect_language(raw)
    categories = official_categories or list(set(_CATEGORY_ALIASES.values()))

    if not raw:
        return {"intent": "empty", "language": lang, "raw": raw}

    norm = _normalize_text(raw)

    # 1. Conversational control intents FIRST (super fast & deterministic)
    if _matches_any(norm, _NOT_THIS_PATTERNS):
        return {"intent": "not_this", "language": lang, "raw": raw}
    if _matches_any(norm, _UNDO_PATTERNS):
        return {"intent": "undo", "language": lang, "raw": raw}
    if _matches_any(norm, _CONFIRM_PATTERNS):
        return {"intent": "confirm", "language": lang, "raw": raw}
    if _matches_any(norm, _ACK_PATTERNS):
        return {"intent": "ack", "language": lang, "raw": raw}

    sel_idx = _extract_selection_index(norm)
    if sel_idx is not None:
        return {"intent": "select_candidate", "selection_index": sel_idx, "language": lang, "raw": raw}

    # 2. Optional Gemini LLM parser for ultra-complex natural sentences
    llm_parsed = _optional_gemini_parse(raw, categories)
    if llm_parsed:
        llm_parsed["language"] = lang
        llm_parsed["raw"] = raw
        llm_parsed["engine"] = "gemini"
        return llm_parsed

    # 3. Built-in zero-cost bilingual parser
    unit_filter, without_unit = _extract_unit(norm)
    intent, op = _detect_operation(without_unit)
    field = _detect_field(without_unit)
    scope_all = _detect_scope_all(without_unit)

    value = None
    is_percent = False
    remainder = without_unit
    if intent == "price_change":
        value, is_percent, remainder = _extract_numeric_value(without_unit)

    target_query = _translate_and_clean_query(remainder)
    category_filter = _detect_category(target_query, norm, categories)

    if not intent:
        # If there's a product match with no explicit action verb, treat as lookup
        if target_query or category_filter:
            intent = "lookup"
            op = "info"
        else:
            intent = "unknown"

    return {
        "intent": intent,
        "op": op,
        "field": field,
        "value": value,
        "is_percent": is_percent,
        "target_query": target_query,
        "unit_filter": unit_filter,
        "category_filter": category_filter,
        "scope_all": scope_all,
        "language": lang,
        "raw": raw,
        "engine": "builtin",
    }


def _round_price(val: float) -> float:
    """Round prices nicely (keep integer if whole, else 2 decimals)."""
    r = round(float(val), 2)
    return float(int(r)) if r.is_integer() else r


def _fmt_rs(val: float) -> str:
    return f"₹{int(val)}" if float(val).is_integer() else f"₹{val:.2f}"


def compute_changes(parsed: dict, target_products: List[dict]) -> Tuple[List[dict], List[str]]:
    """Compute exact before/after field diffs and warnings for target products."""
    intent = parsed.get("intent")
    op = parsed.get("op")
    field = parsed.get("field") or "price"
    value = parsed.get("value")
    is_pct = bool(parsed.get("is_percent"))

    changes: List[dict] = []
    warnings: List[str] = []

    if intent == "price_change":
        if value is None or value < 0:
            return [], ["No valid price amount found in command."]
        if op in ("increase", "decrease") and value == 0:
            return [], ["Price change amount must be greater than 0."]

        for p in target_products:
            old_price = float(p.get("price") or 0)
            old_mrp = float(p.get("mrp") or old_price)
            before: Dict[str, float] = {}
            after: Dict[str, float] = {}

            def calc(base_val: float) -> float:
                if op == "increase":
                    return base_val * (1.0 + value / 100.0) if is_pct else base_val + value
                if op == "decrease":
                    return base_val * (1.0 - value / 100.0) if is_pct else base_val - value
                return value

            if field in ("price", "both"):
                new_price = _round_price(calc(old_price))
                if new_price <= 0:
                    warnings.append(f"Skipped {p.get('name')} — new price would be ≤ ₹0.")
                    continue
                if new_price != old_price:
                    before["price"] = old_price
                    after["price"] = new_price

            if field in ("mrp", "both"):
                new_mrp = _round_price(calc(old_mrp))
                if new_mrp <= 0:
                    warnings.append(f"Skipped {p.get('name')} — new MRP would be ≤ ₹0.")
                    continue
                if new_mrp != old_mrp:
                    before["mrp"] = old_mrp
                    after["mrp"] = new_mrp

            # Keep MRP >= selling price so discount badges stay sensible
            if "price" in after and "mrp" not in after and after["price"] > old_mrp:
                before["mrp"] = old_mrp
                after["mrp"] = after["price"]

            if after:
                changes.append({
                    "product_id": p["id"],
                    "product_name": p.get("name", ""),
                    "unit": p.get("unit", ""),
                    "category": p.get("category", ""),
                    "image_url": p.get("image_url", ""),
                    "before": before,
                    "after": after,
                })

    elif intent == "set_stock":
        target_val = op == "in"
        for p in target_products:
            old_val = bool(p.get("in_stock", True))
            if old_val != target_val:
                changes.append({
                    "product_id": p["id"],
                    "product_name": p.get("name", ""),
                    "unit": p.get("unit", ""),
                    "category": p.get("category", ""),
                    "image_url": p.get("image_url", ""),
                    "before": {"in_stock": old_val},
                    "after": {"in_stock": target_val},
                })

    elif intent == "set_visibility":
        target_val = op == "show"
        for p in target_products:
            old_val = bool(p.get("is_visible", True))
            if old_val != target_val:
                changes.append({
                    "product_id": p["id"],
                    "product_name": p.get("name", ""),
                    "unit": p.get("unit", ""),
                    "category": p.get("category", ""),
                    "image_url": p.get("image_url", ""),
                    "before": {"is_visible": old_val},
                    "after": {"is_visible": target_val},
                })

    elif intent == "set_new":
        target_val = op == "on"
        for p in target_products:
            old_val = bool(p.get("is_newly_launched", False))
            if old_val != target_val:
                changes.append({
                    "product_id": p["id"],
                    "product_name": p.get("name", ""),
                    "unit": p.get("unit", ""),
                    "category": p.get("category", ""),
                    "image_url": p.get("image_url", ""),
                    "before": {"is_newly_launched": old_val},
                    "after": {"is_newly_launched": target_val},
                })

    return changes, warnings


def _needs_safety_confirm(parsed: dict, changes: List[dict]) -> Optional[str]:
    """Return a warning reason string if batch is large/risky and should wait for owner confirmation."""
    lang = parsed.get("language", "en")
    if len(changes) > MAX_AUTO_APPLY_COUNT:
        if lang in ("hi", "hinglish"):
            return f"Ye {len(changes)} products ko badlega. Pakka apply kar doon? Boliye 'haan' ya 'confirm'."
        return f"This will update {len(changes)} products at once. Confirm by saying 'yes' or clicking Apply."

    if parsed.get("intent") == "price_change":
        for ch in changes:
            for k in ("price", "mrp"):
                if k in ch["before"] and k in ch["after"]:
                    old_v = float(ch["before"][k])
                    new_v = float(ch["after"][k])
                    if old_v > 0:
                        pct_jump = abs(new_v - old_v) / old_v * 100.0
                        if pct_jump > MAX_AUTO_APPLY_PCT_JUMP:
                            if lang in ("hi", "hinglish"):
                                return f"Dhyan dijiye: {ch['product_name']} ka {k} {round(pct_jump)}% badal raha hai ({_fmt_rs(old_v)} → {_fmt_rs(new_v)}). Pakka kar doon?"
                            return f"Large change detected: {ch['product_name']} {k} changes by {round(pct_jump)}% ({_fmt_rs(old_v)} → {_fmt_rs(new_v)}). Say 'yes' to confirm."
    return None


def _build_summary_and_speech(parsed: dict, changes: List[dict], applied: bool) -> Tuple[str, str]:
    """Return (summary_text, spoken_reply_text)."""
    lang = parsed.get("language", "en")
    hi = lang in ("hi", "hinglish")
    intent = parsed.get("intent")
    count = len(changes)

    if count == 0:
        msg = "Koi badlav nahi hua (pehle se hi same value hai)." if hi else "No changes needed (already set to that value)."
        return msg, msg

    first = changes[0]
    name = first["product_name"]

    if count == 1:
        if intent == "price_change":
            parts = []
            for k in ("price", "mrp"):
                if k in first["before"] and k in first["after"]:
                    parts.append(f"{k.upper()} {_fmt_rs(first['before'][k])} → {_fmt_rs(first['after'][k])}")
            detail = ", ".join(parts)
            summary = f"{name}: {detail}"
            if applied:
                speech = (
                    f"Ho gaya! {name} ka {detail} kar diya. Galat ho to boliye 'galat hai' ya 'ye wala nahi'."
                    if hi else
                    f"Done! Updated {name}: {detail}. Say 'wrong' to undo, or 'not this one' for other matches."
                )
            else:
                speech = f"{name}: {detail}."
            return summary, speech

        if intent == "set_stock":
            in_s = bool(first["after"].get("in_stock"))
            state_hi = "in stock" if in_s else "out of stock"
            summary = f"{name}: {'In Stock' if in_s else 'Out of Stock'}"
            speech = f"Ho gaya! {name} ko {state_hi} kar diya." if hi else f"Done! Marked {name} as {state_hi}."
            return summary, speech

        if intent == "set_visibility":
            vis = bool(first["after"].get("is_visible"))
            summary = f"{name}: {'Visible' if vis else 'Hidden'}"
            speech = (
                f"Ho gaya! {name} ko {'dikha diya' if vis else 'chupa diya'}."
                if hi else
                f"Done! {name} is now {'visible' if vis else 'hidden'}."
            )
            return summary, speech

        if intent == "set_new":
            nl = bool(first["after"].get("is_newly_launched"))
            summary = f"{name}: {'Newly Launched' if nl else 'Removed from New'}"
            speech = f"Ho gaya! {name} updated." if hi else f"Done! {name} updated."
            return summary, speech

    # Bulk update summary
    if intent == "price_change":
        op = parsed.get("op")
        val = parsed.get("value")
        unit_sym = "%" if parsed.get("is_percent") else "₹"
        val_txt = f"{int(val) if float(val).is_integer() else val}{unit_sym}" if unit_sym == "%" else f"₹{int(val) if float(val).is_integer() else val}"
        summary = f"Updated {count} products ({op} {val_txt})"
        speech = (
            f"Ho gaya! {count} products ka price update kar diya ({op} {val_txt}). Galat ho to boliye 'undo' ya 'galat hai'."
            if hi else
            f"Done! Updated {count} products ({op} {val_txt}). Say 'wrong' or 'undo' anytime to revert."
        )
        return summary, speech

    summary = f"Updated {count} products"
    speech = (
        f"Ho gaya! {count} products update kar diye."
        if hi else
        f"Done! Updated {count} products."
    )
    return summary, speech


def _slim_product(p: dict) -> dict:
    return {
        "id": p["id"],
        "name": p.get("name", ""),
        "price": p.get("price", 0),
        "mrp": p.get("mrp", 0),
        "unit": p.get("unit", ""),
        "category": p.get("category", ""),
        "image_url": p.get("image_url", ""),
        "in_stock": p.get("in_stock", True),
        "is_visible": p.get("is_visible", True),
    }


def plan_jarvis_action(
    command_text: str,
    products: List[dict],
    official_categories: Optional[List[str]] = None,
    override_product_id: Optional[int] = None,
) -> dict:
    """Parse command and produce an execution plan (without modifying the DB)."""
    parsed = parse_command(command_text, official_categories)
    intent = parsed.get("intent")
    lang = parsed.get("language", "en")
    hi = lang in ("hi", "hinglish")

    # Control intents are executed by the route handler using DB/session state
    if intent in ("undo", "not_this", "confirm", "ack", "select_candidate", "empty"):
        return {"status": intent, "parsed": parsed, "language": lang}

    if intent == "unknown":
        msg = (
            "Samajh nahi aaya. Aise boliye: 'Amul Butter ka price 5 badha do', 'Maggi out of stock karo', ya 'galat hai'."
            if hi else
            "Didn't catch that. Try: 'Increase Amul Butter price by 5', 'Set Maggi to 15', or 'Mark Tata Salt out of stock'."
        )
        return {"status": "unknown", "parsed": parsed, "language": lang, "reply": msg, "changes": [], "alternatives": []}

    # Find matching products
    if override_product_id is not None:
        target = [p for p in products if int(p["id"]) == int(override_product_id)]
        alternatives = []
    else:
        target, alternatives = _find_matching_products(
            products,
            parsed.get("target_query") or "",
            parsed.get("unit_filter"),
            parsed.get("category_filter"),
            bool(parsed.get("scope_all")),
        )

    if not target:
        q_label = parsed.get("target_query") or parsed.get("category_filter") or command_text
        msg = (
            f"'{q_label}' naam ka koi product nahi mila."
            if hi else
            f"Couldn't find any product matching '{q_label}'."
        )
        return {"status": "not_found", "parsed": parsed, "language": lang, "reply": msg, "changes": [], "alternatives": []}

    if intent == "lookup":
        items = [_slim_product(p) for p in (target + alternatives)[:8]]
        first = items[0]
        reply = (
            f"{first['name']} ({first['unit']}) ka price {_fmt_rs(first['price'])} hai (MRP {_fmt_rs(first['mrp'])})."
            if hi else
            f"{first['name']} ({first['unit']}) is {_fmt_rs(first['price'])} (MRP {_fmt_rs(first['mrp'])})."
        )
        return {
            "status": "lookup",
            "parsed": parsed,
            "language": lang,
            "reply": reply,
            "matches": items,
            "changes": [],
            "alternatives": [],
        }

    # Compute exact diffs
    changes, warnings = compute_changes(parsed, target)
    if not changes:
        reason = warnings[0] if warnings else (
            "Koi badlav nahi hua — price pehle se hi same hai."
            if hi else
            "No changes needed — already at that value."
        )
        return {
            "status": "no_change",
            "parsed": parsed,
            "language": lang,
            "reply": reason,
            "warnings": warnings,
            "changes": [],
            "alternatives": [_slim_product(a) for a in alternatives],
        }

    safety_msg = _needs_safety_confirm(parsed, changes)
    summary, speech = _build_summary_and_speech(parsed, changes, applied=not bool(safety_msg))

    return {
        "status": "needs_confirm" if safety_msg else "ready_to_apply",
        "parsed": parsed,
        "language": lang,
        "summary": summary,
        "reply": safety_msg or speech,
        "changes": changes,
        "warnings": warnings,
        "alternatives": [_slim_product(a) for a in alternatives],
    }
