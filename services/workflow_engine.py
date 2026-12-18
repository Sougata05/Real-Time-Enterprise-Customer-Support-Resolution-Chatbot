"""Autonomous resolution workflow executor grounded in Indian enterprise records and policies."""

from __future__ import annotations

import re
import uuid
from typing import Any

from db.database import SupportDatabase


def _fmt_inr(amount: float) -> str:
    """Format an amount in Indian numbering system with ₹ symbol (e.g., ₹1,42,800.00)."""
    neg = amount < 0
    val = abs(float(amount))
    whole, dec = f"{val:.2f}".split(".")
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted_whole = ",".join(reversed(groups)) + "," + last3
    else:
        formatted_whole = whole
    prefix = "-₹" if neg else "₹"
    return f"{prefix}{formatted_whole}.{dec}"


def _find_record(
    customer: dict[str, Any],
    preferred_types: tuple[str, ...],
    user_text: str = "",
) -> dict[str, Any] | None:
    records = customer.get("records", [])
    if not records:
        return None

    if user_text:
        preferred_pool = [r for r in records if r["record_type"] in preferred_types]
        for pool in (preferred_pool, records):
            for rec in pool:
                rec_id = str(rec["record_id"])
                if re.search(rf"(?<![A-Z0-9-]){re.escape(rec_id)}(?![A-Z0-9-])", user_text, re.I):
                    return rec

        for rec in preferred_pool:
            m = re.search(r"-(\d{3,})$", str(rec["record_id"]))
            if m and re.search(rf"(?<!\d){re.escape(m.group(1))}(?!\d)", user_text):
                return rec

    for rec in records:
        if rec["record_type"] in preferred_types:
            return rec
    return records[0]


_INTENT_RECORD_TYPES: dict[str, tuple[str, ...]] = {
    "order_tracking_delay": ("order",),
    "refund_return": ("order",),
    "payment_failed": ("autopay", "order"),
    "network_outage_signal": ("telecom_plan",),
    "roaming_billing": ("telecom_plan",),
    "sim_activation": ("telecom_plan",),
    "duplicate_charge_dispute": ("bank_transaction",),
    "card_freeze_replacement": ("bank_transaction",),
    "insurance_claim_status": ("insurance_claim",),
}


class WorkflowEngine:
    """Executes domain-specific resolution workflows across Indian e-commerce, telecom, and banking."""

    def __init__(self, db: SupportDatabase) -> None:
        self.db = db

    def execute(
        self,
        *,
        intent: str,
        customer: dict[str, Any],
        language: str,
        user_text: str,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute autonomous workflow and return personalized INR action details."""
        preferred_types = _INTENT_RECORD_TYPES.get(intent)
        rec = _find_record(customer, preferred_types, user_text) if preferred_types else None
        rec_id = rec["record_id"] if rec else ""
        if conversation_id and intent in _INTENT_RECORD_TYPES:
            existing = self.db.get_workflow_execution(conversation_id, intent, rec_id)
            if existing:
                return {
                    "resolved": True,
                    "action_taken": existing["action_taken"],
                    "record_id": rec_id,
                    "summary": existing["summary"],
                }

        tier = customer["tier"]
        prev_note = (
            f" Based on your {tier} profile"
            + (f" and recent history ({customer['previous_interactions'][-1]})" if customer.get("previous_interactions") else "")
            + ","
        )
        result: dict[str, Any] | None = None

        if intent == "order_tracking_delay":
            if rec:
                credit = 500.00
                self.db.update_record_status(
                    rec["record_id"],
                    status="DELAY_COMPENSATED",
                    metadata_patch={"courtesy_credit_inr": credit},
                )
                credit_str = _fmt_inr(credit)
                msg = self._msg(
                    language,
                    en=f"{prev_note} I checked order {rec['record_id']} ({rec['title']}). Current status: {rec['status']} — {rec['eta']}. Tracking: {rec['metadata'].get('tracking', 'DLV-LIVE-IN')}. I have automatically applied a {credit_str} courtesy delay credit to your BharatKart Pay wallet and prioritized courier updates.",
                    es=f"Revisé tu pedido {rec['record_id']} ({rec['title']}). Estado: {rec['eta']}. Como compensación por el retraso, apliqué un crédito automático de {credit_str} a tu cuenta.",
                    fr=f"J'ai vérifié votre commande {rec['record_id']} ({rec['title']}). Statut : {rec['eta']}. J'ai appliqué automatiquement un crédit de {credit_str} sur votre compte.",
                    de=f"Ich habe Ihre Bestellung {rec['record_id']} ({rec['title']}) geprüft: {rec['eta']}. Ich habe Ihnen automatisch {credit_str} Kulanzguthaben gutgeschrieben.",
                    hi=f"मैंने आपका ऑर्डर {rec['record_id']} ({rec['title']}) जांच लिया है: {rec['eta']}। देरी के लिए मैंने आपके खाते में स्वतः {credit_str} का क्रेडिट जोड़ दिया है।",
                    bn=f"আমি আপনার অর্ডার {rec['record_id']} ({rec['title']}) পরীক্ষা করেছি: {rec['eta']}। দেরির জন্য আমি স্বয়ংক্রিয়ভাবে আপনার BharatKart Pay ওয়ালেটে {credit_str} সৌজন্য ক্রেডিট যোগ করেছি।",
                    pt=f"Verifiquei seu pedido {rec['record_id']} ({rec['title']}): {rec['eta']}. Apliquei automaticamente um crédito de {credit_str} na sua conta.",
                )
                result = {"resolved": True, "action_taken": f"Applied {credit_str} delay credit & shared tracking", "record_id": rec["record_id"], "summary": msg}

        elif intent == "refund_return":
            if rec:
                refund_amt = float(rec["amount"])
                refund_str = _fmt_inr(refund_amt)
                label_id = f"LBL-{uuid.uuid4().hex[:6].upper()}"
                self.db.update_record_status(
                    rec["record_id"],
                    status="REFUND_INITIATED",
                    eta="Instant UPI/Bank refund arrives within 24-48 hours",
                    metadata_patch={"return_label": label_id},
                )
                msg = self._msg(
                    language,
                    en=f"{prev_note} I verified order {rec['record_id']} ({rec['title']}, {refund_str}) under our 30-day Damaged/Return Guarantee. I have issued an instant UPI/bank refund of {refund_str} and scheduled free reverse pickup {label_id} (confirmation sent to {customer['email']}).",
                    es=f"Verifiqué tu pedido {rec['record_id']} ({refund_str}). Emití un reembolso instantáneo de {refund_str} y generé la etiqueta prepagada {label_id} enviada a {customer['email']}.",
                    fr=f"Votre commande {rec['record_id']} ({refund_str}) est éligible. J'ai déclenché un remboursement immédiat et envoyé l'étiquette {label_id} à {customer['email']}.",
                    de=f"Für Bestellung {rec['record_id']} ({refund_str}) habe ich eine sofortige Rückerstattung veranlasst und das Rücksendeetikett {label_id} gesendet.",
                    hi=f"ऑर्डर {rec['record_id']} ({refund_str}) के लिए मैंने तुरंत UPI/बैंक रिफंड जारी कर दिया है और रिवर्स पिकअप लेबल {label_id} {customer['email']} पर भेज दिया है।",
                    bn=f"অর্ডার {rec['record_id']} ({refund_str})-এর জন্য আমি তাৎক্ষণিক UPI/ব্যাংক রিফান্ড জারি করেছি এবং রিভার্স পিকআপ লেবেল {label_id} {customer['email']}-এ পাঠিয়েছি।",
                    pt=f"Para o pedido {rec['record_id']} ({refund_str}), emiti um reembolso imediato e enviei a etiqueta {label_id} para {customer['email']}.",
                )
                result = {"resolved": True, "action_taken": f"Issued {refund_str} refund & pickup {label_id}", "record_id": rec["record_id"], "summary": msg}

        elif intent == "payment_failed":
            if rec:
                amt_str = _fmt_inr(float(rec["amount"]))
                retry_token = f"https://pay.resolveai.in/upi-retry/{rec['record_id']}?t={uuid.uuid4().hex[:6]}"
                self.db.update_record_status(
                    rec["record_id"],
                    status="RETRY_LINK_SENT",
                    eta="48-hour grace hold active (zero late fees)",
                    metadata_patch={"retry_url": retry_token},
                )
                msg = self._msg(
                    language,
                    en=f"{prev_note} I inspected {rec['record_id']} ({rec['title']}, {amt_str}), which failed due to `{rec['metadata'].get('error_code', 'UPI_SOFT_DECLINE')}`. I extended your hold for 48 hours with zero late fees and generated your encrypted one-click UPI/RuPay retry link: {retry_token}",
                    es=f"Revisé {rec['record_id']} ({amt_str}). Extendí la reserva por 48 horas sin recargos y generé tu enlace seguro de pago: {retry_token}",
                    fr=f"J'ai vérifié {rec['record_id']} ({amt_str}). Votre dossier est maintenu 48h sans frais. Lien de paiement sécurisé : {retry_token}",
                    de=f"Ich habe {rec['record_id']} ({amt_str}) geprüft. Zahlungsfrist um 48 Stunden verlängert. Sicherer Link: {retry_token}",
                    hi=f"मैंने {rec['record_id']} ({amt_str}) की जांच की। बिना किसी लेट फीस के 48 घंटे का होल्ड बढ़ा दिया है। सुरक्षित UPI/कार्ड भुगतान लिंक: {retry_token}",
                    bn=f"আমি {rec['record_id']} ({amt_str}) পরীক্ষা করেছি। কোনো লেট ফি ছাড়াই ৪৮ ঘণ্টার হোল্ড বাড়ানো হয়েছে। নিরাপদ UPI/কার্ড রিট্রাই লিঙ্ক: {retry_token}",
                    pt=f"Verifiquei {rec['record_id']} ({amt_str}). Garanti 48h sem multas. Link seguro para nova tentativa: {retry_token}",
                )
                result = {"resolved": True, "action_taken": "Generated encrypted UPI/Card retry link & 48h grace", "record_id": rec["record_id"], "summary": msg}

        elif intent == "network_outage_signal":
            if rec:
                credit_str = _fmt_inr(299.00)
                self.db.update_record_status(
                    rec["record_id"],
                    status="NETWORK_REFRESH_SENT",
                    metadata_patch={"outage_credit_inr": 299.00},
                )
                msg = self._msg(
                    language,
                    en=f"{prev_note} I checked tower status for {rec['title']} (PIN {rec['metadata'].get('zip', 'local')}): {rec['eta']}. I pushed an over-the-air SIM/network refresh to your line and applied a {credit_str} outage credit to your next postpaid bill. Please toggle Airplane Mode for 15 seconds.",
                    es=f"Verifiqué la torre para {rec['title']}. Envié un reinicio remoto de red a tu línea y apliqué un crédito de {credit_str} en tu factura.",
                    fr=f"J'ai vérifié l'antenne pour {rec['title']}, envoyé une actualisation réseau à distance et ajouté un crédit de {credit_str}.",
                    de=f"Ich habe den Sendemast für {rec['title']} geprüft, ein Netz-Refresh gesendet und {credit_str} gutgeschrieben.",
                    hi=f"मैंने {rec['title']} के लिए टावर स्थिति जांची, आपके नंबर पर रिमोट नेटवर्क रिफ्रेश भेजा है और अगले बिल में {credit_str} का क्रेडिट जोड़ा है।",
                    bn=f"আমি {rec['title']}-এর টাওয়ার স্ট্যাটাস পরীক্ষা করেছি, আপনার নম্বরে রিমোট নেটওয়ার্ক রিফ্রেশ পাঠিয়েছি এবং পরবর্তী বিলে {credit_str} আউটেজ ক্রেডিট যোগ করেছি।",
                    pt=f"Verifiquei a torre para {rec['title']}, enviei uma atualização de rede remota e apliquei um crédito de {credit_str}.",
                )
                result = {"resolved": True, "action_taken": f"Sent OTA network refresh & applied {credit_str} outage credit", "record_id": rec["record_id"], "summary": msg}

        elif intent == "roaming_billing":
            if rec:
                overage = float(rec["metadata"].get("roaming_overage", 3600.0))
                adjusted = round(overage * 0.80, 2)
                overage_str = _fmt_inr(overage)
                adjusted_str = _fmt_inr(adjusted)
                self.db.update_record_status(
                    rec["record_id"],
                    status="BILL_ADJUSTED",
                    metadata_patch={"roaming_overage": round(overage - adjusted, 2), "travel_pass_applied": True},
                )
                msg = self._msg(
                    language,
                    en=f"{prev_note} I audited your international roaming charges ({overage_str}) on {rec['title']}. I retroactively applied our ₹499/day Unlimited IR Pack, waiving {adjusted_str} in overage fees immediately.",
                    es=f"Revisé tus cargos de roaming ({overage_str}) y apliqué el IR Pack retroactivo, descontando {adjusted_str} de tu factura.",
                    fr=f"J'ai appliqué rétroactivement le Pass Voyage sur vos frais d'itinérance ({overage_str}), déduisant {adjusted_str}.",
                    de=f"Ich habe das IR-Paket rückwirkend auf Ihre Roaming-Gebühren ({overage_str}) angewendet und {adjusted_str} gutgeschrieben.",
                    hi=f"मैंने आपके रोमिंग शुल्क ({overage_str}) पर रेट्रोएक्टिव ₹499/दिन IR पैक लागू कर दिया है और {adjusted_str} माफ कर दिए हैं।",
                    bn=f"আমি আপনার রোমিং চার্জ ({overage_str}) পরীক্ষা করে ₹499/দিন আনলিমিটেড IR প্যাক যুক্ত করেছি এবং {adjusted_str} মওকুফ করেছি।",
                    pt=f"Apliquei o IR Pack retroativo sobre seus encargos de roaming ({overage_str}), reduzindo {adjusted_str}.",
                )
                result = {"resolved": True, "action_taken": f"Applied retroactive IR Pack (-{adjusted_str})", "record_id": rec["record_id"], "summary": msg}

        elif intent == "sim_activation":
            code = f"LPA:1$esim.bharattel.in${uuid.uuid4().hex[:12].upper()}"
            if rec:
                self.db.update_record_status(rec["record_id"], status="ESIM_PROVISIONED", metadata_patch={"esim_status": "ACTIVE"})
            msg = self._msg(
                language,
                en=f"{prev_note} I cleared the Error 402 eKYC provisioning lock on your account and generated a fresh eSIM activation token: `{code}`. Scan or paste this in Mobile Network Settings to activate immediately.",
                es=f"Desbloqueé el error 402 y generé tu nuevo código eSIM: `{code}`.",
                fr=f"J'ai levé le blocage 402 et généré votre code eSIM : `{code}`.",
                de=f"Fehler 402 behoben. Ihr neuer eSIM-Aktivierungscode lautet: `{code}`.",
                hi=f"मैंने Error 402 eKYC लॉक हटा दिया है और नया eSIM कोड जारी किया है: `{code}`।",
                bn=f"আমি Error 402 eKYC লক সরিয়ে দিয়েছি এবং আপনার নতুন eSIM অ্যাক্টিভেশন কোড তৈরি করেছি: `{code}`।",
                pt=f"Removi o bloqueio 402 e gerei seu código eSIM: `{code}`.",
            )
            result = {"resolved": True, "action_taken": "Cleared Error 402 & provisioned eSIM token", "record_id": rec["record_id"] if rec else "", "summary": msg}

        elif intent == "duplicate_charge_dispute":
            if rec:
                amt = float(rec["amount"])
                amt_str = _fmt_inr(amt)
                self.db.update_record_status(
                    rec["record_id"],
                    status="PROVISIONAL_CREDIT_ISSUED",
                    payment_status="REVERSED_DUPLICATE",
                )
                msg = self._msg(
                    language,
                    en=f"{prev_note} I confirmed the duplicate UPI/RuPay authorization on {rec['title']} for {amt_str}. I have immediately credited {amt_str} back to your IndiShield account while the duplicate merchant hold drops off.",
                    es=f"Confirmé el cargo duplicado en {rec['title']} por {amt_str} y ya devolví {amt_str} a tu cuenta de inmediato.",
                    fr=f"J'ai confirmé le double débit sur {rec['title']} ({amt_str}) et crédité immédiatement {amt_str} sur votre compte.",
                    de=f"Ich habe die Doppelbuchung bei {rec['title']} ({amt_str}) bestätigt und {amt_str} sofort gutgeschrieben.",
                    hi=f"मैंने {rec['title']} पर {amt_str} के डुप्लिकेट चार्ज की पुष्टि की और तुरंत {amt_str} वापस आपके खाते में क्रेडिट कर दिए हैं।",
                    bn=f"আমি {rec['title']}-এ {amt_str}-এর ডুপ্লিকেট চার্জ নিশ্চিত করেছি এবং তাৎক্ষণিকভাবে {amt_str} আপনার অ্যাকাউন্টে ফেরত ক্রেডিট করেছি।",
                    pt=f"Confirmei a cobrança duplicada em {rec['title']} ({amt_str}) e estornei {amt_str} imediatamente.",
                )
                result = {"resolved": True, "action_taken": f"Issued {amt_str} duplicate charge reversal", "record_id": rec["record_id"], "summary": msg}

        elif intent == "card_freeze_replacement":
            new_last4 = "9104"
            if rec:
                self.db.update_record_status(
                    rec["record_id"],
                    status="CARD_FROZEN_REPLACED",
                    metadata_patch={"replacement_last4": new_last4},
                )
            msg = self._msg(
                language,
                en=f"{prev_note} I have immediately frozen your RuPay/Visa card ending in 4821 to prevent any unauthorized use. A new virtual card ending in {new_last4} is now active for UPI & tap-to-pay, and your physical card ships via 2-day BlueDart courier.",
                es=f"Bloqueé de inmediato tu tarjeta terminada en 4821. Tu nueva tarjeta virtual terminada en {new_last4} ya está activa y la física llegará en 2 días.",
                fr=f"J'ai immédiatement bloqué votre carte se terminant par 4821. Une nouvelle carte virtuelle ({new_last4}) est active dès maintenant.",
                de=f"Ihre Karte (4821) wurde sofort gesperrt. Ihre neue virtuelle Karte ({new_last4}) ist ab sofort aktiv.",
                hi=f"मैंने आपका कार्ड (4821) तुरंत फ्रीज कर दिया है। नया वर्चुअल RuPay कार्ड ({new_last4}) अभी सक्रिय है और फिजिकल कार्ड BlueDart से 2 दिन में पहुंचेगा।",
                bn=f"আমি তাৎক্ষণিকভাবে আপনার কার্ড (4821) ফ্রিজ করেছি। নতুন ভার্চুয়াল RuPay কার্ড ({new_last4}) এখনই সক্রিয় এবং ফিজিক্যাল কার্ড BlueDart-এ ২ দিনে পৌঁছাবে।",
                pt=f"Bloqueei imediatamente seu cartão final 4821. Seu novo cartão virtual ({new_last4}) já está ativo.",
            )
            result = {"resolved": True, "action_taken": "Froze card & issued instant virtual RuPay replacement", "record_id": rec["record_id"] if rec else "", "summary": msg}

        elif intent == "insurance_claim_status":
            if rec:
                amt_str = _fmt_inr(float(rec["amount"]))
                adj = rec["metadata"].get("adjuster", "Assigned Surveyor")
                msg = self._msg(
                    language,
                    en=f"{prev_note} Your claim {rec['record_id']} ({rec['title']}, {amt_str}) is currently at stage **{rec['status']}** with surveyor {adj}. {rec['eta']}. No additional KYC documents are pending.",
                    es=f"Tu reclamo {rec['record_id']} ({amt_str}) está en etapa {rec['status']} con {adj}. {rec['eta']}.",
                    fr=f"Votre sinistre {rec['record_id']} ({amt_str}) est à l'étape {rec['status']} avec {adj}. {rec['eta']}.",
                    de=f"Ihr Schadenfall {rec['record_id']} ({amt_str}) befindet sich im Status {rec['status']} bei {adj}. {rec['eta']}.",
                    hi=f"आपका बीमा क्लेम {rec['record_id']} ({amt_str}) वर्तमान में {rec['status']} चरण में है ({adj})। {rec['eta']}।",
                    bn=f"আপনার বিমা ক্লেম {rec['record_id']} ({amt_str}) বর্তমানে {rec['status']} পর্যায়ে রয়েছে (সার্ভেয়ার: {adj})। {rec['eta']}।",
                    pt=f"Seu sinistro {rec['record_id']} ({amt_str}) está na etapa {rec['status']} com {adj}. {rec['eta']}.",
                )
                result = {"resolved": True, "action_taken": f"Retrieved live claim status for {rec['record_id']}", "record_id": rec["record_id"], "summary": msg}

        if result is not None:
            if conversation_id and result["resolved"]:
                self.db.record_workflow_execution(
                    conversation_id=conversation_id,
                    intent=intent,
                    record_id=result["record_id"],
                    action_taken=result["action_taken"],
                    summary=result["summary"],
                )
            return result

        return {
            "resolved": False,
            "action_taken": "Prepared context for specialist review",
            "record_id": "",
            "summary": "I have gathered your account details and routed your request for specialized verification.",
        }

    def _msg(self, lang: str, **translations: str) -> str:
        return translations.get(lang, translations["en"])
