"""Automatic language detection and multilingual localization helpers."""

from __future__ import annotations

import re
from typing import Any

LANGUAGE_NAMES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "hi": "Hindi",
    "bn": "Bengali",
    "pt": "Portuguese",
}

_LANGUAGE_MARKERS: dict[str, set[str]] = {
    "es": {
        "donde", "esta", "mi", "paquete", "pedido", "llegado", "todavia", "quiero",
        "devolver", "reembolso", "pago", "rechazado", "fallo", "tengo", "senal",
        "cobraron", "dos", "veces", "tarjeta", "perdi", "necesito", "hablar", "agente",
        "hola", "ayuda", "por", "favor", "reclamo", "seguro", "roaming", "factura",
        "dinero", "cuenta", "alguien", "robo", "ahora", "mismo", "gracias",
    },
    "fr": {
        "ou", "est", "mon", "colis", "livraison", "retard", "veux", "retourner",
        "remboursement", "paiement", "echoue", "pas", "reseau", "signal", "carte",
        "debitee", "deux", "fois", "facture", "itinerance", "bonjour", "aide", "merci",
        "parler", "humain", "conseiller", "commande", "article", "casse",
    },
    "de": {
        "wo", "bleibt", "mein", "paket", "bestellung", "verspaetet", "moechte",
        "rueckerstattung", "beschaedigten", "artikel", "kein", "netz", "signal",
        "handy", "hilfe", "bitte", "rechnung", "karte", "zahlung", "danke", "hallo",
    },
    "pt": {
        "onde", "esta", "meu", "pacote", "pedido", "atrasado", "quero", "reembolso",
        "devolver", "pagamento", "falhou", "cartao", "cobrado", "duas", "vezes",
        "obrigado", "ajuda", "por", "favor", "nao", "sinal", "rede", "fatura",
    },
}

# Localized response building blocks for core lifecycle moments.
LOCALIZED_TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "empathy_angry": "I'm truly sorry for the frustration and inconvenience this has caused you, {name}. I completely understand why you're upset, and I'm taking ownership to fix this right away.",
        "empathy_concerned": "I understand how important this is, {name}, and I'm glad you reached out. Let me take care of this for you right away.",
        "greeting_warm": "Hi {name}! I'm happy to help you with this.",
        "escalate_notice": "Because this requires specialized attention ({reason}), I'm transferring you right now to a senior human specialist. I have already sent your full conversation history, account profile, issue classification, and a suggested resolution so you won't have to repeat anything.",
        "escalated_followup": "I've added your update directly to your live specialist's screen—they have your full context and will reply right away.",
        "survey_prompt": "Your issue has been resolved! Could you take 5 seconds to rate your experience (1-5 stars)? Your feedback directly improves our AI support.",
        "proactive_delay": "Hi {name}, we noticed your {brand} order {record_id} ({title}) is experiencing a courier delay ({eta}). We've proactively applied a ₹500 courtesy credit to your account—reply here if you'd like to reschedule or cancel.",
        "proactive_payment": "Hi {name}, heads up from {brand}: your UPI/card payment for {record_id} ({title}) failed ({eta}). We've placed a 48-hour hold with zero late fees—reply 'retry' to receive your instant secure payment link.",
        "proactive_telecom": "Hi {name}, {brand} detected tower degradation near your PIN code affecting {title}. Our network team is resolving it and we've pre-queued a ₹299 outage credit. Reply here if your signal is still down.",
    },
    "es": {
        "empathy_angry": "Lamento mucho la frustración y los inconvenientes que esto te ha causado, {name}. Entiendo perfectamente tu molestia y me encargo de resolverlo de inmediato.",
        "empathy_concerned": "Entiendo lo importante que es esto, {name}. Permíteme revisarlo y ayudarte de inmediato.",
        "greeting_warm": "¡Hola {name}! Con mucho gusto te ayudo con esto.",
        "escalate_notice": "Debido a que este caso requiere atención especializada ({reason}), te estoy transfiriendo ahora mismo con un especialista humano. Ya envié todo tu historial, perfil y resolución sugerida para que no tengas que repetir nada.",
        "escalated_followup": "He añadido tu actualización directamente a la pantalla de tu especialista en vivo—ya tiene todo tu contexto y responderá enseguida.",
        "survey_prompt": "¡Tu caso ha sido resuelto! ¿Podrías calificar tu experiencia del 1 al 5?",
        "proactive_delay": "Hola {name}, notamos un retraso en tu pedido {record_id} ({title}) de {brand}. Hemos aplicado un crédito preventivo de ₹500 a tu cuenta.",
        "proactive_payment": "Hola {name}, aviso de {brand}: el pago de {record_id} ({title}) falló ({eta}). Guardamos tu orden por 48 horas sin recargos.",
        "proactive_telecom": "Hola {name}, {brand} detectó una degradación de señal en tu zona para {title}. Ya aplicamos un crédito preventivo de ₹299.",
    },
    "fr": {
        "empathy_angry": "Je suis sincèrement désolé pour la frustration que cela vous cause, {name}. Je comprends tout à fait votre mécontentement et je m'en occupe immédiatement.",
        "empathy_concerned": "Je comprends l'importance de votre demande, {name}. Je vérifie cela tout de suite pour vous.",
        "greeting_warm": "Bonjour {name} ! Je suis ravi de pouvoir vous aider.",
        "escalate_notice": "Comme cette situation nécessite une expertise humaine ({reason}), je vous transfère immédiatement à un conseiller senior avec tout votre historique et votre profil afin que vous n'ayez rien à répéter.",
        "escalated_followup": "J'ai transmis votre mise à jour directement sur l'écran de votre conseiller—il dispose de tout votre contexte et va vous répondre sans attendre.",
        "survey_prompt": "Votre demande est résolue ! Pourriez-vous noter votre expérience de 1 à 5 ?",
        "proactive_delay": "Bonjour {name}, nous avons détecté un retard de livraison pour {record_id} ({title}) chez {brand}. Un crédit de ₹500 a été ajouté automatiquement.",
        "proactive_payment": "Bonjour {name}, alerte {brand} : le paiement pour {record_id} ({title}) a échoué ({eta}). Votre dossier est maintenu 48h sans frais.",
        "proactive_telecom": "Bonjour {name}, {brand} a détecté une perturbation réseau affectant {title}. Un crédit de ₹299 est prêt sur votre compte.",
    },
    "de": {
        "empathy_angry": "Es tut mir sehr leid für den Ärger und die Unannehmlichkeiten, {name}. Ich verstehe Ihren Frust vollkommen und kümmere mich sofort darum.",
        "empathy_concerned": "Ich verstehe, wie wichtig das ist, {name}. Ich prüfe das sofort für Sie.",
        "greeting_warm": "Hallo {name}! Ich helfe Ihnen gerne dabei.",
        "escalate_notice": "Da dies eine spezielle Prüfung erfordert ({reason}), übergebe ich Ihren Fall jetzt direkt an einen menschlichen Spezialisten inklusive vollständigem Verlauf und Kundenprofil.",
        "escalated_followup": "Ich habe Ihre Nachricht direkt auf den Bildschirm Ihres Live-Spezialisten weitergeleitet—er hat Ihren vollständigen Verlauf und antwortet sofort.",
        "survey_prompt": "Ihr Anliegen wurde gelöst! Bitte bewerten Sie Ihren Support von 1 bis 5 Sternen.",
        "proactive_delay": "Hallo {name}, bei Ihrer {brand}-Bestellung {record_id} ({title}) gibt es eine Lieferverzögerung. Wir haben Ihnen vorsorglich ₹500 gutgeschrieben.",
        "proactive_payment": "Hallo {name}, Hinweis von {brand}: Die Zahlung für {record_id} ({title}) ist fehlgeschlagen ({eta}).",
        "proactive_telecom": "Hallo {name}, {brand} hat eine Netzstörung in Ihrer Region festgestellt. Eine Gutschrift über ₹299 wurde vorgemerkt.",
    },
    "hi": {
        "empathy_angry": "आपको हुई परेशानी के लिए मुझे सच में बहुत खेद है, {name}। मैं आपकी नाराज़गी समझता हूँ और इसे तुरंत हल करने की ज़िम्मेदारी ले रहा हूँ।",
        "empathy_concerned": "मैं समझता हूँ कि यह आपके लिए कितना ज़रूरी है, {name}। मैं अभी आपकी मदद करता हूँ।",
        "greeting_warm": "नमस्ते {name}! मैं आपकी सहायता करने के लिए तैयार हूँ।",
        "escalate_notice": "इस मामले में विशेषज्ञ सहायता ({reason}) की आवश्यकता है, इसलिए मैं आपकी पूरी चैट और प्रोफ़ाइल एक वरिष्ठ मानव एजेंट को भेज रहा हूँ ताकि आपको कुछ भी दोहराना न पड़े।",
        "escalated_followup": "मैंने आपका अपडेट सीधे आपके लाइव विशेषज्ञ की स्क्रीन पर जोड़ दिया है—उनके पास आपकी पूरी जानकारी है और वे तुरंत जवाब देंगे।",
        "survey_prompt": "आपकी समस्या हल हो गई है! कृपया 1 से 5 के बीच अपना अनुभव रेट करें।",
        "proactive_delay": "नमस्ते {name}, {brand} के आपके ऑर्डर {record_id} ({title}) में देरी देखी गई है। हमने आपके खाते में ₹500 का क्रेडिट जोड़ दिया है।",
        "proactive_payment": "नमस्ते {name}, {brand} सूचना: {record_id} ({title}) का UPI/कार्ड भुगतान विफल हो गया ({eta})। हमने बिना किसी लेट फीस के 48 घंटे का होल्ड रखा है।",
        "proactive_telecom": "नमस्ते {name}, {brand} ने आपके पिन कोड क्षेत्र में नेटवर्क समस्या का पता लगाया है। ₹299 का आउटेज क्रेडिट तैयार किया गया है।",
    },
    "bn": {
        "empathy_angry": "আপনার যে অসুবিধা ও বিরক্তি হয়েছে তার জন্য আমি আন্তরিকভাবে দুঃখিত, {name}। আমি আপনার ক্ষোভ সম্পূর্ণ বুঝতে পারছি এবং এখনই এটি সমাধানের দায়িত্ব নিচ্ছি।",
        "empathy_concerned": "আমি বুঝতে পারছি এটি আপনার জন্য কতটা জরুরি, {name}। আমি এখনই বিষয়টি দেখে সমাধান করছি।",
        "greeting_warm": "নমস্কার {name}! আমি আপনাকে সাহায্য করতে প্রস্তুত।",
        "escalate_notice": "এই বিষয়টি বিশেষজ্ঞ সহায়তার দাবি রাখে ({reason}), তাই আমি এখনই আপনার সম্পূর্ণ চ্যাট ইতিহাস, প্রোফাইল এবং প্রস্তাবিত সমাধানসহ একজন সিনিয়র হিউম্যান স্পেশালিস্টের কাছে ট্রান্সফার করছি—আপনাকে কিছুই পুনরাবৃত্তি করতে হবে না।",
        "escalated_followup": "আমি আপনার আপডেটটি সরাসরি আপনার লাইভ বিশেষজ্ঞের স্ক্রিনে যোগ করেছি—তাঁর কাছে আপনার সম্পূর্ণ তথ্য রয়েছে এবং তিনি শীঘ্রই উত্তর দেবেন।",
        "survey_prompt": "আপনার সমস্যাটি সমাধান হয়েছে! অনুগ্রহ করে ১ থেকে ৫ স্টারে আপনার অভিজ্ঞতা রেট করুন—আপনার মতামত আমাদের AI আরও উন্নত করতে সাহায্য করে।",
        "proactive_delay": "নমস্কার {name}, আমরা লক্ষ্য করেছি {brand}-এর আপনার অর্ডার {record_id} ({title}) কুরিয়ারে দেরি হচ্ছে ({eta})। আমরা আগে থেকেই আপনার অ্যাকাউন্টে ₹500 সৌজন্য ক্রেডিট যোগ করেছি।",
        "proactive_payment": "নমস্কার {name}, {brand} থেকে জরুরি বার্তা: {record_id} ({title})-এর UPI/কার্ড পেমেন্ট বিফল হয়েছে ({eta})। কোনো লেট ফি ছাড়াই ৪৮ ঘণ্টার হোল্ড রাখা হয়েছে—তৎক্ষণাৎ লিঙ্কের জন্য 'retry' লিখুন।",
        "proactive_telecom": "নমস্কার {name}, {brand} আপনার পিন কোড এলাকায় টাওয়ার সমস্যার কারণে {title}-এ প্রভাব শনাক্ত করেছে। আমাদের টিম কাজ করছে এবং ₹299 আউটেজ ক্রেডিট প্রস্তুত রাখা হয়েছে।",
    },
    "pt": {
        "empathy_angry": "Sinto muito pela frustração e pelo transtorno, {name}. Entendo perfeitamente sua insatisfação e vou resolver isso imediatamente.",
        "empathy_concerned": "Entendo a importância disso, {name}. Vou verificar e ajudar agora mesmo.",
        "greeting_warm": "Olá {name}! Terei prazer em ajudar com isso.",
        "escalate_notice": "Como este caso exige atendimento especializado ({reason}), estou transferindo agora para um especialista humano com todo o seu histórico e perfil completo.",
        "escalated_followup": "Adicionei sua atualização diretamente à tela do seu especialista ao vivo—ele já tem todo o seu contexto e responderá em seguida.",
        "survey_prompt": "Seu caso foi resolvido! Poderia avaliar seu atendimento de 1 a 5 estrelas?",
        "proactive_delay": "Olá {name}, notamos um atraso no pedido {record_id} ({title}) da {brand}. Aplicamos um crédito de ₹500 automaticamente.",
        "proactive_payment": "Olá {name}, aviso da {brand}: o pagamento de {record_id} ({title}) falhou ({eta}).",
        "proactive_telecom": "Olá {name}, a {brand} detectou instabilidade de sinal na sua região e reservou um crédito de ₹299.",
    },
}

# Multilingual cross-lingual keyword boost for intent normalization when user writes non-English.
MULTILINGUAL_TO_EN_HINTS: dict[str, str] = {
    "paquete": "package",
    "pedido": "order",
    "retrasado": "delayed",
    "atrasado": "delayed",
    "llegado": "arrived",
    "colis": "package",
    "livraison": "delivery",
    "retard": "delay",
    "paket": "package",
    "bestellung": "order",
    "verspaetet": "delayed",
    "ऑर्डर": "order",
    "पैकेज": "package",
    "रिफंड": "refund",
    "पेमेंट": "payment",
    "नेटवर्क": "network",
    "सिग्नल": "signal",
    "कार्ड": "card",
    "टूटा": "damaged",
    "देवोल्वेर": "return",
    "devolver": "return",
    "reembolso": "refund",
    "remboursement": "refund",
    "rueckerstattung": "refund",
    "pago": "payment",
    "paiement": "payment",
    "zahlung": "payment",
    "pagamento": "payment",
    "rechazado": "declined",
    "echoue": "failed",
    "falhou": "failed",
    "senal": "signal",
    "reseau": "network",
    "netz": "network",
    "cobraron": "charged",
    "debitee": "charged",
    "cobrado": "charged",
    "dos veces": "twice",
    "deux fois": "twice",
    "duas vezes": "twice",
    "tarjeta": "card",
    "carte": "card",
    "cartao": "card",
    "perdi": "lost",
    "bloque": "freeze",
    "bloquearla": "freeze",
    "seguro": "insurance",
    "reclamo": "claim",
    "agente": "human agent",
    "humano": "human",
    "supervisor": "supervisor",
    "transferencia": "wire transfer",
    "robo": "stolen",
    "no autorizada": "unauthorized",
    "itinerance": "roaming",
    "factura": "bill",
    "facture": "bill",
    # Hinglish / Indian English hints
    "paisa": "money",
    "kat gaya": "debited",
    "nahi aaya": "not arrived delayed",
    "kahan hai": "where is",
    "tuta hua": "damaged broken",
    "saman": "item",
    "wapas": "refund return",
    "band hai": "down outage",
    "nahi aa raha": "no signal",
    "यूपीआई": "upi payment",
    # Bengali & Banglish hints
    "প্যাকেজ": "package",
    "অর্ডার": "order",
    "পার্সেল": "package",
    "দেরি": "delayed",
    "আসেনি": "not arrived delayed",
    "কোথায়": "where is",
    "ভাঙা": "damaged broken",
    "ক্ষতিগ্রস্ত": "damaged",
    "নষ্ট": "damaged broken",
    "রিফান্ড": "refund",
    "ফেরত": "refund return",
    "পেমেন্ট": "payment",
    "ইউপিআই": "upi payment",
    "বিফল": "failed",
    "ফেল": "failed",
    "নেটওয়ার্ক": "network",
    "সিগন্যাল": "signal",
    "টাওয়ার": "tower",
    "রোমিং": "roaming",
    "বিল": "bill",
    "কার্ড": "card",
    "দুইবার": "twice",
    "দুবার": "twice",
    "কেটে": "charged debited",
    "হারিয়ে": "lost",
    "ব্লক": "freeze block",
    "বিমা": "insurance",
    "ক্লেম": "claim",
    "চুরি": "stolen fraud",
    "অবৈধ": "unauthorized",
    "ট্রান্সফার": "wire transfer",
    "এজেন্ট": "human agent",
    "সুপারভাইজার": "supervisor",
    "ম্যানেজার": "manager",
    "টাকা": "money",
    "amar": "my",
    "kothay": "where is",
    "asheni": "not arrived delayed",
}


def detect_language(text: str, fallback: str = "en") -> tuple[str, float]:
    """Detect language code (en, es, fr, de, hi, pt) and detection confidence."""
    if not text or not text.strip():
        return fallback, 0.5

    # Devanagari Unicode block -> Hindi
    if re.search(r"[\u0900-\u097F]", text):
        return "hi", 0.99

    # Bengali Unicode block -> Bengali
    if re.search(r"[\u0980-\u09FF]", text):
        return "bn", 0.99

    lowered = text.lower()
    # Strip accents for robust matching of typed informal Spanish/French/Portuguese/German
    tokens = set(re.findall(r"[a-zA-Záéíóúñüàèùçôêîäöß]+", lowered))

    scores: dict[str, float] = {lang: 0.0 for lang in _LANGUAGE_MARKERS}
    for lang, markers in _LANGUAGE_MARKERS.items():
        overlap = tokens & markers
        scores[lang] = float(len(overlap))

    # Diacritic tie-breakers
    if any(ch in lowered for ch in ("¿", "¡", "ñ")):
        scores["es"] += 1.5
    if any(ch in lowered for ch in ("ç", "ã", "õ")):
        scores["pt"] += 1.5
    if any(ch in lowered for ch in ("é", "è", "ê", "à", "ù")) and "ñ" not in lowered:
        scores["fr"] += 0.8
    if any(ch in lowered for ch in ("ä", "ö", "ü", "ß")):
        scores["de"] += 1.5

    best_lang, best_score = max(scores.items(), key=lambda x: x[1])
    if best_score >= 2.0 or (best_score >= 1.5 and len(tokens) <= 6):
        conf = min(0.98, 0.72 + 0.06 * best_score)
        return best_lang, round(conf, 2)

    return "en", 0.90


def inject_multilingual_english_hints(text: str) -> str:
    """Append English semantic equivalents for non-English keywords to aid intent accuracy."""
    lowered = text.lower()
    hints = [en_kw for foreign_kw, en_kw in MULTILINGUAL_TO_EN_HINTS.items() if foreign_kw in lowered]
    if not hints:
        return text
    return f"{text} {' '.join(hints)}"


def localize(lang: str, key: str, **kwargs: Any) -> str:
    """Format a localized template string, falling back to English."""
    table = LOCALIZED_TEMPLATES.get(lang, LOCALIZED_TEMPLATES["en"])
    template = table.get(key, LOCALIZED_TEMPLATES["en"].get(key, ""))
    return template.format(**kwargs)
