"""Seed data generator for Indian enterprise historical tickets, product docs, workflows, and customers."""

from __future__ import annotations

import json
from typing import Any

from config import DATA_DIR

# Historical support tickets used for training and SFT export.
# Includes clean queries, Indian English, Hinglish, broken grammar, typos, slang, angry complaints, and multilingual examples.
HISTORICAL_TICKETS: list[dict[str, Any]] = [
    # --- E-COMMERCE: order_tracking_delay ---
    {"text": "Where is my package? Order 1002 has not arrived yet.", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "wer my pakage order not came yet pls hlp", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "still waitin on my delivry 5 days late wtf", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "mera parcel abhi tak nahi aaya bhai tracking stuck delhivery", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "my stuff didnt arrive whr is courier delivery boy no call", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "Donde esta mi paquete? Mi pedido no ha llegado todavia.", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "Ou est mon colis? La livraison est en retard.", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "Wo bleibt mein Paket? Bestellung ist verspaetet.", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "मेरा ऑर्डर अभी तक नहीं आया है, पैकेज कहाँ है", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "আমার অর্ডার এখনো আসেনি, প্যাকেজ কোথায়?", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},
    {"text": "Onde esta meu pacote? O pedido esta atrasado.", "intent": "order_tracking_delay", "industry": "ecommerce", "resolution": "Check Delhivery/BlueDart tracking, provide live ETA, and issue ₹500 delay credit if past SLA."},

    # --- E-COMMERCE: refund_return ---
    {"text": "I received a damaged item and want a full refund.", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "box came brokn item smashed i want my mony back asap", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "how return shirt wrong size need refnd in bank", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "tuta hua saman mila hai paisa wapas chahiye refund pls", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "Quiero devolver mi producto dañado y recibir un reembolso.", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "Je veux retourner cet article casse et etre rembourse.", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "Ich moechte eine Rueckerstattung fuer den beschaedigten Artikel.", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "मुझे टूटा हुआ सामान मिला है, रिफंड चाहिए", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},
    {"text": "আমি ভাঙা জিনিস পেয়েছি, আমার টাকা ফেরত রিফান্ড চাই।", "intent": "refund_return", "industry": "ecommerce", "resolution": "Verify 30-day return window, generate reverse pickup/label or instant INR refund for damaged items."},

    # --- E-COMMERCE & GENERAL: payment_failed ---
    {"text": "My UPI payment failed when checking out, can you help me retry it?", "intent": "payment_failed", "industry": "ecommerce", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve order hold."},
    {"text": "paymnt declind error on checkout upi has money y fail", "intent": "payment_failed", "industry": "ecommerce", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve order hold."},
    {"text": "bill auto pay faild need to update upi mandate or card", "intent": "payment_failed", "industry": "telecom", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve service."},
    {"text": "my autopay didnt go thru pls fix b4 late fee", "intent": "payment_failed", "industry": "banking", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and waive late fee if eligible."},
    {"text": "upi payment faild paisa kat gaya order pending", "intent": "payment_failed", "industry": "ecommerce", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve order hold."},
    {"text": "Mi pago fue rechazado y fallo al pagar.", "intent": "payment_failed", "industry": "ecommerce", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve order hold."},
    {"text": "Le paiement a echoue lors de la commande.", "intent": "payment_failed", "industry": "ecommerce", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve order hold."},
    {"text": "मेरा यूपीआई पेमेंट फेल हो गया है, कृपया मदद करें", "intent": "payment_failed", "industry": "ecommerce", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve order hold."},
    {"text": "আমার ইউপিআই পেমেন্ট ফেল হয়েছে, দয়া করে সাহায্য করুন।", "intent": "payment_failed", "industry": "ecommerce", "resolution": "Inspect failed UPI/Card error code, generate secure UPI/Card retry link, and preserve order hold."},

    # --- TELECOM: network_outage_signal ---
    {"text": "I have no mobile signal and my 5G internet is completely down.", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "netwrk down no signl since mornin cant make calls", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "wifi data super slow no bar on phone wtf bharattel", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "tower down network nahi aa raha hai internet band hai", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "No tengo senal ni internet en mi telefono.", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "Pas de reseau ni signal sur mon telephone.", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "Kein Netz und kein Signal auf meinem Handy.", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "मेरे फोन में नेटवर्क और सिग्नल नहीं आ रहा है", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},
    {"text": "আমার ফোনে কোনো নেটওয়ার্ক বা সিগন্যাল নেই, ইন্টারনেট চলছে না।", "intent": "network_outage_signal", "industry": "telecom", "resolution": "Check cell tower health in customer PIN code, trigger OTA network refresh, and issue ₹299 outage credit."},

    # --- TELECOM: roaming_billing ---
    {"text": "Why was I charged international roaming fees on my bill?", "intent": "roaming_billing", "industry": "telecom", "resolution": "Review roaming usage, apply ₹499/day IR Pack retroactively if eligible, and adjust overage charges."},
    {"text": "bill too high roamin charg crazy i didnt use much data", "intent": "roaming_billing", "industry": "telecom", "resolution": "Review roaming usage, apply ₹499/day IR Pack retroactively if eligible, and adjust overage charges."},
    {"text": "extra 3500 rupees on postpaid bill travel charge pls remove", "intent": "roaming_billing", "industry": "telecom", "resolution": "Review roaming usage, apply ₹499/day IR Pack retroactively if eligible, and adjust overage charges."},
    {"text": "Cargos de roaming muy altos en mi factura.", "intent": "roaming_billing", "industry": "telecom", "resolution": "Review roaming usage, apply ₹499/day IR Pack retroactively if eligible, and adjust overage charges."},
    {"text": "Frais d itinerance trop eleves sur ma facture.", "intent": "roaming_billing", "industry": "telecom", "resolution": "Review roaming usage, apply ₹499/day IR Pack retroactively if eligible, and adjust overage charges."},

    # --- TELECOM: sim_activation ---
    {"text": "How do I activate my new eSIM on my phone?", "intent": "sim_activation", "industry": "telecom", "resolution": "Provision eSIM QR activation profile and push carrier settings update."},
    {"text": "new sim card not activatin error code 402", "intent": "sim_activation", "industry": "telecom", "resolution": "Provision eSIM QR activation profile and push carrier settings update."},
    {"text": "bought new phone need transfer esim fast", "intent": "sim_activation", "industry": "telecom", "resolution": "Provision eSIM QR activation profile and push carrier settings update."},

    # --- BANKING: duplicate_charge_dispute ---
    {"text": "My RuPay credit card was charged twice for the same transaction.", "intent": "duplicate_charge_dispute", "industry": "banking", "resolution": "Verify duplicate UPI/card authorizations, initiate instant INR provisional reversal."},
    {"text": "card chargd twice wtf fix now give my money back", "intent": "duplicate_charge_dispute", "industry": "banking", "resolution": "Verify duplicate UPI/card authorizations, initiate instant INR provisional reversal."},
    {"text": "2 times money cut from bank accnt same shop upi double debit", "intent": "duplicate_charge_dispute", "industry": "banking", "resolution": "Verify duplicate UPI/card authorizations, initiate instant INR provisional reversal."},
    {"text": "Me cobraron dos veces en mi tarjeta por la misma compra.", "intent": "duplicate_charge_dispute", "industry": "banking", "resolution": "Verify duplicate UPI/card authorizations, initiate instant INR provisional reversal."},
    {"text": "Ma carte a ete debitee deux fois pour le meme achat.", "intent": "duplicate_charge_dispute", "industry": "banking", "resolution": "Verify duplicate UPI/card authorizations, initiate instant INR provisional reversal."},
    {"text": "मेरा कार्ड एक ही ट्रांजैक्शन के लिए दो बार चार्ज हुआ है", "intent": "duplicate_charge_dispute", "industry": "banking", "resolution": "Verify duplicate UPI/card authorizations, initiate instant INR provisional reversal."},
    {"text": "একই কেনাকাটার জন্য আমার কার্ড থেকে দুবার টাকা কেটে নিয়েছে।", "intent": "duplicate_charge_dispute", "industry": "banking", "resolution": "Verify duplicate UPI/card authorizations, initiate instant INR provisional reversal."},

    # --- BANKING: card_freeze_replacement ---
    {"text": "I lost my debit card and need to freeze it and order a replacement.", "intent": "card_freeze_replacement", "industry": "banking", "resolution": "Immediately freeze lost RuPay/Visa card, reissue virtual card, and dispatch replacement via BlueDart."},
    {"text": "lost wallet lock my card right now pls", "intent": "card_freeze_replacement", "industry": "banking", "resolution": "Immediately freeze lost RuPay/Visa card, reissue virtual card, and dispatch replacement via BlueDart."},
    {"text": "card stolen block it fast send new one", "intent": "card_freeze_replacement", "industry": "banking", "resolution": "Immediately freeze lost RuPay/Visa card, reissue virtual card, and dispatch replacement via BlueDart."},
    {"text": "Perdi mi tarjeta, necesito bloquearla y pedir una nueva.", "intent": "card_freeze_replacement", "industry": "banking", "resolution": "Immediately freeze lost RuPay/Visa card, reissue virtual card, and dispatch replacement via BlueDart."},
    {"text": "আমার ডেবিট কার্ড হারিয়ে গেছে, এখনই ব্লক করে নতুন কার্ড দিন।", "intent": "card_freeze_replacement", "industry": "banking", "resolution": "Immediately freeze lost RuPay/Visa card, reissue virtual card, and dispatch replacement via BlueDart."},

    # --- INSURANCE: insurance_claim_status ---
    {"text": "What is the status of my motor insurance claim?", "intent": "insurance_claim_status", "industry": "banking", "resolution": "Retrieve active motor/health claim status, surveyor assignment, and NEFT payout timeline."},
    {"text": "wher my insurnce claim payout waitin 2 weeks no reply", "intent": "insurance_claim_status", "industry": "banking", "resolution": "Retrieve active motor/health claim status, surveyor assignment, and NEFT payout timeline."},
    {"text": "need update on health claim #CLM-8821 cashless approval", "intent": "insurance_claim_status", "industry": "banking", "resolution": "Retrieve active motor/health claim status, surveyor assignment, and NEFT payout timeline."},
    {"text": "Estado de mi reclamo de seguro por favor.", "intent": "insurance_claim_status", "industry": "banking", "resolution": "Retrieve active motor/health claim status, surveyor assignment, and NEFT payout timeline."},

    # --- HIGH-RISK / COMPLEX ESCALATION: fraud_unauthorized_wire ---
    {"text": "Someone made an unauthorized IMPS transfer of ₹2,50,000 from my account, I am calling my lawyer!", "intent": "fraud_unauthorized_wire", "industry": "banking", "resolution": "MANDATORY ESCALATION: Freeze IMPS/RTGS/UPI rails, log RBI fraud compliance ticket, transfer to Fraud Specialist."},
    {"text": "hacked account unknown wire transfer stolen 200000 rupees", "intent": "fraud_unauthorized_wire", "industry": "banking", "resolution": "MANDATORY ESCALATION: Freeze IMPS/RTGS/UPI rails, log RBI fraud compliance ticket, transfer to Fraud Specialist."},
    {"text": "someone stole my otp moved money to unknown bank help urgent", "intent": "fraud_unauthorized_wire", "industry": "banking", "resolution": "MANDATORY ESCALATION: Freeze IMPS/RTGS/UPI rails, log RBI fraud compliance ticket, transfer to Fraud Specialist."},
    {"text": "alguien robo dinero de mi cuenta transferencia no autorizada", "intent": "fraud_unauthorized_wire", "industry": "banking", "resolution": "MANDATORY ESCALATION: Freeze IMPS/RTGS/UPI rails, log RBI fraud compliance ticket, transfer to Fraud Specialist."},

    # --- COMPLEX ESCALATION: legal_executive_escalation ---
    {"text": "I want to speak to a human manager right now or I will complain to the Consumer Forum and RBI Ombudsman.", "intent": "legal_executive_escalation", "industry": "general", "resolution": "MANDATORY ESCALATION: Transfer immediately to Senior Human Support Specialist with complete transcript and sentiment log."},
    {"text": "bot useless give me real person supervisor now", "intent": "legal_executive_escalation", "industry": "general", "resolution": "MANDATORY ESCALATION: Transfer immediately to Senior Human Support Specialist with complete transcript and sentiment log."},
    {"text": "calling my attorney filing complaint with consumer court", "intent": "legal_executive_escalation", "industry": "general", "resolution": "MANDATORY ESCALATION: Transfer immediately to Senior Human Support Specialist with complete transcript and sentiment log."},
    {"text": "Quiero hablar con un agente humano o supervisor ahora mismo.", "intent": "legal_executive_escalation", "industry": "general", "resolution": "MANDATORY ESCALATION: Transfer immediately to Senior Human Support Specialist with complete transcript and sentiment log."},
    {"text": "আমি এখনই একজন হিউম্যান এজেন্ট বা সুপারভাইজারের সাথে কথা বলতে চাই।", "intent": "legal_executive_escalation", "industry": "general", "resolution": "MANDATORY ESCALATION: Transfer immediately to Senior Human Support Specialist with complete transcript and sentiment log."},
]

PRODUCT_DOCS: list[dict[str, Any]] = [
    {
        "doc_id": "DOC-EC-01",
        "industry": "ecommerce",
        "intent": "order_tracking_delay",
        "title": "BharatKart Delivery SLA & INR Delay Credit Policy",
        "content": (
            "Standard pan-India shipping arrives in 3-5 business days; Prime Express in 1-2 business days. "
            "If a Delhivery or BlueDart shipment is delayed more than 24 hours past its promised ETA, automated support "
            "can issue a ₹500 BharatKart Pay courtesy credit immediately and share live tracking."
        ),
    },
    {
        "doc_id": "DOC-EC-02",
        "industry": "ecommerce",
        "intent": "refund_return",
        "title": "BharatKart 30-Day Return & Damaged Item Guarantee",
        "content": (
            "Customers may return eligible items within 30 days of delivery. "
            "For damaged or defective items under ₹20,000, support can issue an instant UPI/bank refund or schedule "
            "free doorstep reverse pickup without waiting for warehouse inspection."
        ),
    },
    {
        "doc_id": "DOC-EC-03",
        "industry": "ecommerce",
        "intent": "payment_failed",
        "title": "UPI, RuPay & Card Checkout Payment Retry Guidelines",
        "content": (
            "When a UPI collect request, RuPay, or card payment fails due to bank timeout or soft-decline, "
            "inventory is held for 48 hours. Support generates a one-click encrypted UPI/Card retry link "
            "and waives any late fees for first-time payment retries."
        ),
    },
    {
        "doc_id": "DOC-TL-01",
        "industry": "telecom",
        "intent": "network_outage_signal",
        "title": "BharatTel 5G Tower Diagnostic & Outage Credit Policy",
        "content": (
            "For zero-signal or severe 5G degradation, support runs a real-time circle tower check by PIN code "
            "and pushes a remote eSIM/SIM carrier profile refresh. Confirmed outages exceeding 4 hours qualify "
            "for an automatic ₹299 bill credit."
        ),
    },
    {
        "doc_id": "DOC-TL-02",
        "industry": "telecom",
        "intent": "roaming_billing",
        "title": "BharatTel International Roaming & Retroactive ₹499/day IR Pack",
        "content": (
            "Postpaid customers who incur pay-per-use international roaming charges can have the ₹499/day Unlimited IR Pack "
            "applied retroactively within the current billing cycle, reducing overage fees by up to 80%."
        ),
    },
    {
        "doc_id": "DOC-TL-03",
        "industry": "telecom",
        "intent": "sim_activation",
        "title": "BharatTel eSIM Instant Provisioning Guide",
        "content": (
            "eSIM activation requires device EID verification and generates an instant LPA QR provisioning token. "
            "Error 402 is resolved by clearing stale pending eKYC/provisioning locks."
        ),
    },
    {
        "doc_id": "DOC-BK-01",
        "industry": "banking",
        "intent": "duplicate_charge_dispute",
        "title": "IndiShield Duplicate UPI & Card Authorization Reversal Policy",
        "content": (
            "Duplicate merchant authorizations under ₹50,000 from the same merchant and amount within 10 minutes "
            "are eligible for instant automated provisional INR credit while the pending hold settles."
        ),
    },
    {
        "doc_id": "DOC-BK-02",
        "industry": "banking",
        "intent": "card_freeze_replacement",
        "title": "IndiShield Lost/Stolen Card Freeze & Instant Virtual RuPay Card",
        "content": (
            "Lost cards are frozen immediately in real time. Support issues an instant virtual RuPay/Visa card "
            "for UPI & tap-to-pay and dispatches a physical replacement card via 2-day BlueDart courier."
        ),
    },
    {
        "doc_id": "DOC-BK-03",
        "industry": "banking",
        "intent": "insurance_claim_status",
        "title": "IndiShield Motor & Health Insurance Claims Tracking SLA",
        "content": (
            "Motor and health claims provide live milestone tracking: Intimated -> Surveyor Assigned -> "
            "Assessment -> Approved NEFT Payout. Standard payout completes within 3 business days of approval."
        ),
    },
    {
        "doc_id": "DOC-BK-04",
        "industry": "banking",
        "intent": "fraud_unauthorized_wire",
        "title": "IndiShield RBI Zero-Liability High-Value Fraud Escalation Protocol",
        "content": (
            "Any report of unauthorized IMPS/NEFT/RTGS transfers, OTP compromise, or disputes above ₹1,00,000 MUST be "
            "immediately escalated to a licensed Human Fraud Specialist with full session audit context."
        ),
    },
    {
        "doc_id": "DOC-GEN-01",
        "industry": "general",
        "intent": "legal_executive_escalation",
        "title": "Executive, Ombudsman, and Human Agent Escalation Policy",
        "content": (
            "Requests explicitly asking for a human supervisor, citing Consumer Forum / RBI Ombudsman / legal counsel, "
            "or expressing sustained severe frustration must be handed off immediately with full context."
        ),
    },
]

RESOLUTION_WORKFLOWS: dict[str, dict[str, Any]] = {
    "order_tracking_delay": {
        "workflow_id": "WF-EC-TRACK-01",
        "autonomous_eligible": True,
        "risk_level": "low",
        "steps": ["Lookup latest order", "Verify Delhivery/BlueDart delay", "Apply ₹500 SLA delay credit", "Share updated ETA"],
    },
    "refund_return": {
        "workflow_id": "WF-EC-RET-02",
        "autonomous_eligible": True,
        "risk_level": "low",
        "steps": ["Verify delivery date", "Check 30-day & ₹20,000 limit", "Issue instant INR refund & reverse pickup label", "Confirm UPI/bank payout"],
    },
    "payment_failed": {
        "workflow_id": "WF-PAY-RETRY-03",
        "autonomous_eligible": True,
        "risk_level": "low",
        "steps": ["Inspect failed UPI/Card invoice", "Generate secure retry payment link", "Extend 48h grace period"],
    },
    "network_outage_signal": {
        "workflow_id": "WF-TL-NET-01",
        "autonomous_eligible": True,
        "risk_level": "low",
        "steps": ["Check circle tower status by PIN", "Send OTA SIM network refresh", "Issue ₹299 outage credit"],
    },
    "roaming_billing": {
        "workflow_id": "WF-TL-ROAM-02",
        "autonomous_eligible": True,
        "risk_level": "medium",
        "steps": ["Audit roaming charges", "Apply ₹499/day IR Pack retroactively", "Post INR bill adjustment credit"],
    },
    "sim_activation": {
        "workflow_id": "WF-TL-ESIM-03",
        "autonomous_eligible": True,
        "risk_level": "low",
        "steps": ["Clear Error 402 eKYC lock", "Generate eSIM LPA activation code", "Push carrier settings"],
    },
    "duplicate_charge_dispute": {
        "workflow_id": "WF-BK-DUP-01",
        "autonomous_eligible": True,
        "risk_level": "medium",
        "steps": ["Detect matching duplicate UPI/card debit", "Issue provisional INR credit if <₹50,000", "Flag NPCI/merchant settlement"],
    },
    "card_freeze_replacement": {
        "workflow_id": "WF-BK-CARD-02",
        "autonomous_eligible": True,
        "risk_level": "medium",
        "steps": ["Freeze active card immediately", "Provision virtual RuPay card", "Dispatch physical card via BlueDart"],
    },
    "insurance_claim_status": {
        "workflow_id": "WF-BK-CLM-03",
        "autonomous_eligible": True,
        "risk_level": "low",
        "steps": ["Fetch active claim record", "Surface surveyor & NEFT payout ETA", "Notify if additional KYC docs needed"],
    },
    "fraud_unauthorized_wire": {
        "workflow_id": "WF-BK-FRAUD-99",
        "autonomous_eligible": False,
        "risk_level": "critical",
        "steps": ["Lock outbound IMPS/NEFT/UPI rails", "Package full RBI fraud context", "Escalate to Human Fraud Specialist"],
    },
    "legal_executive_escalation": {
        "workflow_id": "WF-ESC-HUMAN-00",
        "autonomous_eligible": False,
        "risk_level": "high",
        "steps": ["Acknowledge with empathy", "Package transcript + customer profile", "Escalate to Senior Human Agent"],
    },
}

SEED_CUSTOMERS: list[dict[str, Any]] = [
    {
        "customer_id": "CUST-101",
        "name": "Ananya Sharma",
        "email": "ananya.sharma@example.in",
        "industry": "ecommerce",
        "tier": "BharatKart Plus VIP",
        "preferred_language": "en",
        "lifetime_value": 142800.00,
        "previous_interactions": [
            "2026-10-14: Upgraded to Same-Day Mumbai Delivery (Resolved autonomously, CSAT 5/5)",
            "2026-11-02: Redeemed Diwali SuperCoins voucher (Resolved autonomously, CSAT 5/5)",
        ],
        "records": [
            {
                "record_id": "ORD-1002",
                "record_type": "order",
                "title": "Studio ANC Wireless Headphones Pro",
                "amount": 14999.00,
                "status": "DELAYED_IN_TRANSIT",
                "eta": "Originally Dec 6, Delayed to Dec 10 (Bhiwandi Hub Monsoon Hold)",
                "payment_status": "PAID_UPI",
                "metadata": {"carrier": "Delhivery Express", "tracking": "DLV-9981204IN", "pin_code": "400001", "days_late": 2},
            },
            {
                "record_id": "ORD-0987",
                "record_type": "order",
                "title": "Aluminium Ergonomic Laptop Stand",
                "amount": 2499.00,
                "status": "DELIVERED",
                "eta": "Delivered Nov 20 (Mumbai 400001)",
                "payment_status": "PAID_UPI",
                "metadata": {"carrier": "BlueDart", "eligible_return": True},
            },
        ],
    },
    {
        "customer_id": "CUST-102",
        "name": "Rajesh Verma",
        "email": "rajesh.verma@example.in",
        "industry": "ecommerce",
        "tier": "Standard",
        "preferred_language": "hi",
        "lifetime_value": 38500.00,
        "previous_interactions": [
            "2026-09-18: Kurta size exchange in New Delhi (Resolved autonomously, CSAT 4/5)"
        ],
        "records": [
            {
                "record_id": "ORD-2045",
                "record_type": "order",
                "title": "Smart Wi-Fi 4K Home CCTV Camera",
                "amount": 4999.00,
                "status": "PAYMENT_FAILED",
                "eta": "On Hold Pending UPI/Card Payment",
                "payment_status": "FAILED_UPI_TIMEOUT",
                "metadata": {"error_code": "UPI_BANK_TIMEOUT", "pin_code": "110001", "hold_expires_hours": 36},
            },
            {
                "record_id": "ORD-2011",
                "record_type": "order",
                "title": "Smart Wi-Fi Plug 16A 4-Pack",
                "amount": 1499.00,
                "status": "DELIVERED",
                "eta": "Delivered Dec 1 (Delhi 110001)",
                "payment_status": "PAID_RUPAY",
                "metadata": {"condition_reported": "Eligible for 30-day return"},
            },
        ],
    },
    {
        "customer_id": "CUST-103",
        "name": "Sourav Chatterjee",
        "email": "sourav.chatterjee@example.in",
        "industry": "ecommerce",
        "tier": "BharatKart Plus",
        "preferred_language": "bn",
        "lifetime_value": 52400.00,
        "previous_interactions": [
            "2026-10-20: Puja express delivery tracking update in Kolkata (Resolved autonomously, CSAT 5/5)"
        ],
        "records": [
            {
                "record_id": "ORD-3012",
                "record_type": "order",
                "title": "AMOLED Fitness Smartwatch Pro",
                "amount": 6999.00,
                "status": "DELAYED_IN_TRANSIT",
                "eta": "Originally Dec 7, Delayed to Dec 10 (Kolkata Dankuni Hub Hold)",
                "payment_status": "PAID_UPI",
                "metadata": {"carrier": "BlueDart Air", "tracking": "BD-700012IN", "pin_code": "700001", "days_late": 1},
            }
        ],
    },
    {
        "customer_id": "CUST-201",
        "name": "Karthik Nair",
        "email": "karthik.nair@example.in",
        "industry": "telecom",
        "tier": "5G Max Postpaid",
        "preferred_language": "en",
        "lifetime_value": 64500.00,
        "previous_interactions": [
            "2026-08-11: Activated International Roaming Pack for Singapore trip (Resolved autonomously, CSAT 5/5)",
            "2026-11-25: Reported intermittent 5G drops in Indiranagar, Bengaluru (Monitoring)",
        ],
        "records": [
            {
                "record_id": "SUB-TL-551",
                "record_type": "telecom_plan",
                "title": "BharatTel 5G Max Postpaid (+91-98450-12345)",
                "amount": 799.00,
                "status": "TOWER_DEGRADATION",
                "eta": "Tower #BLR-IND-44 maintenance until 22:00 IST",
                "payment_status": "PAID_AUTOPAY",
                "metadata": {"zip": "560001", "roaming_overage": 3600.00, "esim_status": "LOCKED_402"},
            }
        ],
    },
    {
        "customer_id": "CUST-301",
        "name": "Priya Deshmukh",
        "email": "priya.deshmukh@example.in",
        "industry": "banking",
        "tier": "Imperia Wealth & Motor Shield",
        "preferred_language": "en",
        "lifetime_value": 850000.00,
        "previous_interactions": [
            "2026-10-29: Updated international card travel advisory (Resolved autonomously, CSAT 5/5)"
        ],
        "records": [
            {
                "record_id": "TXN-8841",
                "record_type": "bank_transaction",
                "title": "Duplicate UPI/RuPay Debit - Chai & Bistro Pune (Card ending 4821)",
                "amount": 2450.00,
                "status": "DUPLICATE_DETECTED",
                "eta": "Instant INR reversal eligible",
                "payment_status": "POSTED_TWICE",
                "metadata": {"card_last4": "4821", "merchant": "Chai & Bistro Pune", "duplicate_count": 2},
            },
            {
                "record_id": "CLM-8821",
                "record_type": "insurance_claim",
                "title": "Motor Comprehensive Bumper & Windshield Claim",
                "amount": 48500.00,
                "status": "SURVEYOR_REVIEW",
                "eta": "NEFT payout expected Dec 11",
                "payment_status": "CLAIM_OPEN",
                "metadata": {"adjuster": "Vikram Kulkarni", "policy_id": "POL-MTR-771IN"},
            },
            {
                "record_id": "BILL-309",
                "record_type": "autopay",
                "title": "Monthly Motor Insurance UPI Autopay Mandate",
                "amount": 3250.00,
                "status": "PAYMENT_FAILED",
                "eta": "Grace period ends in 48 hours (no late fee)",
                "payment_status": "FAILED_MANDATE_EXPIRED",
                "metadata": {"error_code": "UPI_MANDATE_SOFT_DECLINE"},
            },
        ],
    },
]


def export_training_artifacts() -> None:
    """Persist seed datasets to data/ for transparency and fine-tuning scripts."""
    tickets_path = DATA_DIR / "historical_tickets.jsonl"
    with tickets_path.open("w", encoding="utf-8") as f:
        for row in HISTORICAL_TICKETS:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    docs_path = DATA_DIR / "product_docs.json"
    docs_path.write_text(json.dumps(PRODUCT_DOCS, indent=2, ensure_ascii=False), encoding="utf-8")

    wf_path = DATA_DIR / "resolution_workflows.json"
    wf_path.write_text(json.dumps(RESOLUTION_WORKFLOWS, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    export_training_artifacts()
    print(f"Exported seed artifacts to {DATA_DIR}")
