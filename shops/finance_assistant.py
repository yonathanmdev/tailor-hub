"""Read-only finance reports, question validation and offline fallback."""
import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from math import log, sqrt

from django.core.exceptions import ValidationError
from django.db.models import F, Sum
from django.urls import reverse
from django.utils.translation import gettext as _, gettext_lazy

from .finance import filter_by_state, finance_summary, ledger_orders, period_range, sales

LABELS = {
    "summary": gettext_lazy("Financial summary"),
    "total": gettext_lazy("Total order value"),
    "paid": gettext_lazy("Payments received"),
    "final_payments": gettext_lazy("Payments at pickup"),
    "balance": gettext_lazy("Balance due"),
    "debtors": gettext_lazy("Balance due"),
    "deposits": gettext_lazy("Deposits"),
    "delivered": gettext_lazy("Delivered sales"),
    "average": gettext_lazy("Average order value"),
    "unpriced": gettext_lazy("Orders without prices"),
    "count": gettext_lazy("Orders"),
}
SUGGESTIONS = (
    gettext_lazy("Financial summary"), gettext_lazy("Who owes me?"),
    LABELS["paid"], LABELS["deposits"], LABELS["delivered"], LABELS["average"], LABELS["unpriced"],
)

# Nearby examples can share words ("paid", "unpaid", "paid in advance").
# Keep the training data local and independent of questions and shop records.
EXAMPLES = {
    "summary": (
        "finance", "finances", "financial summary", "financial report", "financial overview", "financial status",
        "finance report", "want to see finances",
        "summary", "order totals", "business doing", "shop doing", "money overview", "financial performance",
        "ፋይናንስ", "የገንዘብ ሪፖርት", "የፋይናንስ ማጠቃለያ", "የሂሳብ ማጠቃለያ", "ማጠቃለያ",
    ),
    "total": (
        "total order value", "orders worth", "value orders", "total value", "total orders worth",
        "order total", "total order amount", "total price", "gross order value",
        "ጠቅላላ ዋጋ", "የትዕዛዞች ዋጋ", "የትዕዛዞቹ ጠቅላላ ዋጋ", "የትእዛዞች ድምር", "ጠቅላላ የትዕዛዝ ዋጋ",
    ),
    "paid": (
        "paid", "amount paid", "total payments", "payments", "payment", "money received", "received",
        "collected", "money collected", "customers paid", "customers pay", "paid orders", "money coming in",
        "income", "make", "made", "earn", "earned", "bring in", "collect", "receive", "total cash collected",
        "money got", "total income", "income earned", "payments received", "till intake", "takings",
        "deposits and final payments", "deposits and payments at pickup",
        "የተከፈለ ገንዘብ", "የገባ ገንዘብ", "ቀብድ እና ቀሪ ክፍያ", "ቀብድና ቀሪ ክፍያ", "ቀብድና ቀሪ ክፍያ ገባ",
        "የተከፈለ", "የተከፈለው ገንዘብ", "ተከፈለ", "ተከፍሏል", "ገቢ", "ገቢው", "ገቢዬ", "ገቢያችን", "ገባ", "አገኘሁ", "ክፍያ",
        "ሰራሁ", "ገንዘብ ሰራሁ", "ገቢ ሰራሁ",
    ),
    "final_payments": (
        "final payments", "final payment", "final payments received", "collected at pickup",
        "payments at pickup", "paid at pickup", "customers pay at pickup", "balances collected", "balances paid at pickup",
        "ቀሪ ክፍያ ተከፈለ", "ቀሪ ክፍያ ገባ", "የተከፈለ ቀሪ ክፍያ", "ቀሪ ሂሳብ ተከፈለ", "የተከፈለ ቀሪ ሂሳብ",
        "ልብሱን ሲወስዱ የተከፈለ", "ሲወስዱ ተከፈለ",
    ),
    "balance": (
        "balance", "balance due", "amount due", "due", "outstanding balance", "outstanding", "unpaid",
        "still owed", "owed", "customers owe", "remains unpaid", "left to pay", "left to collect", "still due",
        "unpaid balance", "money still outstanding", "outstanding payments", "remaining balance", "receivables",
        "payment due", "payments due", "total unpaid amount", "customer debt", "money customers owe",
        "ቀሪ ሂሳብ", "ቀሪው ሂሳብ", "ቀሪ ክፍያ", "ቀሪ", "ቀረ", "ያልተከፈለ", "ያልተከፈለ ገንዘብ", "ዕዳ", "እዳ", "ይቀራል",
        "ደንበኞች ስንት ብር ይቀርባቸዋል", "ቀሪ ሂሳብ ስንት ነው",
    ),
    "debtors": (
        "who owes", "who owes most", "who still owes money", "which customers owe money",
        "which customer owes most", "which customers have not paid", "who has not paid",
        "who has unpaid orders", "customers with balances", "list debtors", "top debtors",
        "largest balances", "who hasn't paid", "who has outstanding balances",
        "ማን አልከፈለም", "ማን ቀሪ ሂሳብ አለበት", "ቀሪ ሂሳብ ያለባቸው ደንበኞች", "ባለዕዳዎች", "ባለእዳዎች",
    ),
    "deposits": (
        "deposit", "deposits", "total deposits", "advance payments", "advances", "paid in advance",
        "deposits paid", "customers paid in deposits", "customers pay in deposits", "total deposit amount",
        "down payments", "deposits received", "collected deposits", "down payment", "prepayments",
        "receive deposits", "take deposits", "collect deposits",
        "ቀብድ", "ቀብዱ", "የቀብድ ድምር", "ጠቅላላ ቀብድ", "የቅድሚያ ክፍያ", "ቀብድ ተከፈለ", "ቀብድ ገባ",
    ),
    "delivered": (
        "sales", "delivered sales", "sales total", "revenue", "sales revenue", "sell", "sold",
        "delivered orders worth", "value delivered orders", "delivered orders", "completed sales",
        "total delivered order value", "total revenue", "earn in sales",
        "ሽያጭ", "የሽያጭ መጠን", "ጠቅላላ ሽያጭ", "የተሰጡ ትዕዛዞች ዋጋ", "ሸጥን", "ሸጥኩ", "ሽያጭ ሰራሁ",
    ),
    "average": (
        "average order value", "average", "average order price", "average per order",
        "average size order", "average order amount", "average ticket",
        "አማካይ ዋጋ", "አማካይ የትዕዛዝ ዋጋ", "የትዕዛዞች አማካይ ዋጋ",
    ),
    "unpriced": (
        "unpriced orders", "price pending", "missing prices", "orders without prices",
        "orders need prices", "orders no price", "orders need pricing", "unpriced", "many unpriced orders",
        "ዋጋ ያልተወሰነላቸው ትዕዛዞች", "ዋጋ የሌላቸው ትዕዛዞች", "ዋጋ የሌላቸው",
    ),
    "count": (
        "many orders", "order count", "number orders", "ትዕዛዞች", "የትዕዛዞች ብዛት", "ስንት ትዕዛዞች አሉ",
        "ትዕዛዝ ሰራሁ", "ትዕዛዞች ሰራሁ",
    ),
}

DATES = {
    "all": ("all time", "ever", "overall", "ሁሉም ጊዜ", "እስካሁን"),
    "today": ("today", "todays", "ዛሬ", "የዛሬ", "የዛሬው", "ዛሬስ", "ዛሬን"),
    "yesterday": ("yesterday", "previous day", "ትናንት", "ትላንት", "ትናንትና", "ትላንትና", "የትናንት", "የትላንት"),
    "this_week": ("this week", "current week", "በዚህ ሳምንት", "የዚህ ሳምንት", "ይህ ሳምንት"),
    "last_week": ("last week", "previous week", "ባለፈው ሳምንት", "ያለፈው ሳምንት", "በአለፈው ሳምንት"),
    "month": ("this month", "current month", "በዚህ ወር", "የዚህ ወር", "ይህ ወር"),
    "last_month": ("last month", "previous month", "ባለፈው ወር", "ያለፈው ወር", "በአለፈው ወር"),
}
FILLER = set("""
    a all am an are as at be been by can could did do does far for from get give has have how i
    is it me much my of on our please s see show so tell that the there this us was we were
    what whats you your in birr etb placed
    ምን ያህል ያክል ምንያህል ስንት ስንትብር ስንትነው ነው ናቸው አለ ብር እባክህ አሳየኝ ንገረኝ እስቲ
    sintbirr sintbir bir nw endet neber በድምሩ
""".split())

# Colloquial Amharic and Latin-script Amharic. Normalize whole words only so
# names and unsupported date qualifiers still reach the scope checks.
_ALIASES = {
    variant: word
    for word, variants in {
        "ዛሬ": "zare zaree zarie yezare",
        "ትናንት": "tinant tilant tnant tlant tinantna tilantna",
        "በዚህ": "በዚ bezi bezih",
        "ባለፈው": "balefew",
        "ወር": "wer",
        "ሳምንት": "samint samnt",
        "ስንት": "sint snt",
        "ሰራሁ": (
            "ሰራው ሰራን ተሰራ የሰራሁት የሰራነው ሰርቻለሁ ሰርቻለው ሰርተናል ሰርቼ "
            "seraw sraw serahu srahu seran sran serichalehu serchalehu"
        ),
        "ገቢ": "አገኘን gebi",
        "ተከፈለ": "ተቀበልኩ ተቀበልን tekefele",
        "ገባ": "ገባልኝ ገባልን አስገባሁ geba gebalign gebalgn asgebahu asgebaw",
        "ቀብድ": "kebd qebd ከቀብድ",
        "ቀሪ": "keri qeri",
        "ክፍያ": "kfiya kifia kifya kifeya ክፍያው",
        "እና": "ena",
        "ሂሳብ": "hisab",
        "ሽያጭ": "ሽያጩ shiyach shyach",
    }.items()
    for variant in variants.split()
}


def _terms(text):
    return set(re.findall(r"[^\W_]+", text.casefold())) - FILLER


# Binary TF-IDF nearest neighbour. Rare words carry more information than
# "order" or "total". Index only the bundled examples, never a user's text.
_SAMPLES = [(intent, _terms(text)) for intent, examples in EXAMPLES.items() for text in examples]
_FREQUENCY = Counter(term for _, sample in _SAMPLES for term in sample)
_WEIGHT = {term: (1 + log(len(_SAMPLES) / count)) ** 2 for term, count in _FREQUENCY.items()}
_VOCABULARY = {
    intent: _terms(" ".join(examples)) | {"order", "orders", "total", "amount", "money", "ጠቅላላ", "ትዕዛዞች"}
    for intent, examples in EXAMPLES.items()
}


def _weight(terms):
    return sum(_WEIGHT[word] for word in terms)


def basic_intent(terms):
    # Reject unknown qualifiers like names or dates, and combinations that
    # have no corresponding calculation (e.g. "average deposit").
    if not terms or not terms.issubset(_WEIGHT) or terms in ({"pay"}, {"order"}):
        return None
    length = _weight(terms)
    scores = {}
    for intent, sample in _SAMPLES:
        score = _weight(terms & sample) / sqrt(length * _weight(sample))
        scores[intent] = max(score, scores.get(intent, 0))
    best, second = sorted(scores, key=scores.get, reverse=True)[:2]
    if scores[best] < 0.65 or scores[best] - scores[second] < 0.08 or not terms.issubset(_VOCABULARY[best]):
        return None
    return best


def question_branch(question, branches, selected):
    """Recognize an exact branch name only within the authenticated shop."""
    if not question or len(question) > 200:
        raise ValidationError(_("Enter a question of up to 200 characters."))
    matched = selected
    for branch in branches:
        name = re.compile(r"(?<!\w)" + re.escape(branch.name) + r"(?!\w)", re.IGNORECASE)
        if not name.search(question):
            continue
        if matched and matched != branch:
            raise ValidationError(_("Choose one branch or clear the branch filter."))
        matched = branch
        question = name.sub(" ", question)
    return question.strip(), matched


def question_parts(question):
    """Keep explicit dates and unsupported scopes out of the model's discretion."""
    if not question or len(question) > 200:
        raise ValidationError(_("Enter a question of up to 200 characters."))
    words = re.findall(r"[^\W_]+", question.casefold().replace("ሠ", "ሰ").replace("ሥ", "ስ"))
    text = " " + " ".join(_ALIASES.get(word, word) for word in words) + " "
    text = text.replace(" ስንት new ", " ").replace(" min yahl ", " ")
    period = None
    for key, phrases in DATES.items():
        for phrase in phrases:
            if f" {phrase} " in text:
                if period and period != key:
                    raise ValidationError(_("Ask about one date range at a time."))
                period = key
                text = text.replace(f" {phrase} ", " ")

    terms = _terms(text)
    if terms.intersection({
        "profit", "profits", "expense", "expenses", "costs", "loss", "ትርፍ", "ወጪ", "ትርፌ", "ወጪዎች",
        "tirf", "trf", "wochi", "wechi", "kesara", "ኪሳራ",
    }):
        raise ValidationError(_("MEKES does not track expenses, so I can’t calculate profit or loss."))
    if not terms or re.search(r"\b(i|we) (owe|pay|paid)\b|\d|[<>]", question.casefold()):
        raise unclear_question()
    if terms.intersection({
        "delete", "update", "cancel", "remove", "change", "ignore", "branch", "ቅርንጫፍ",
        "year", "tomorrow", "quarter", "usd", "euro", "ነገ", "ዓመት", "አመት", "compare", "versus",
        "january", "february", "march", "april", "june", "july", "august", "september",
        "october", "november", "december",
    }):
        raise unclear_question()
    # Only the value of orders can be averaged. A count of a subset must
    # never become a total of all orders or a monetary amount.
    if terms.intersection({"average", "per", "አማካይ", "many", "number", "count"}) and terms.intersection({
        "deposit", "deposits", "paid", "unpaid", "delivered", "sales", "payments", "balance", "ቀብድ", "ቀሪ",
    }):
        raise unclear_question()
    return terms, period


def unclear_question():
    return ValidationError(_("I couldn’t identify a supported figure. What would you like to know about your orders?"))


def interpret_question(question):
    """Match common wording when the optional model is unavailable."""
    terms, period = question_parts(question)
    intent = basic_intent(terms)
    if not intent:
        raise unclear_question()
    return intent, period


def _largest_balances(orders):
    due = (
        orders.values("customer_id", "customer__full_name", "customer__branch__name")
        .annotate(cents=Sum(F("value_cents") - F("deposit_cents")))
        .order_by("-cents", "customer__full_name", "customer_id")[:5]
    )
    return [
        {"id": row["customer_id"], "name": row["customer__full_name"],
         "branch": row["customer__branch__name"], "balance": Decimal(row["cents"]).scaleb(-2)}
        for row in due
    ]


def answer_question(shop, branch_id, period, intent, today):
    """All monetary values come from the owner's report, including archived sales."""
    start, end = period_range(period, today)
    state = "pending" if intent == "unpriced" else ""
    basis = {"paid": "payments", "final_payments": "payments", "delivered": "pickups"}.get(intent, "orders")
    orders = filter_by_state(sales(shop, branch_id), state)
    totals = finance_summary(orders, start, end)
    count, unpriced = totals["count"], totals["unpriced"]
    if intent == "delivered":
        count, unpriced = totals["pickups"], totals["unpriced_pickups"]
    priced = count - unpriced
    value = totals.get(intent)
    customers = []
    if intent == "average":
        value = (totals["total"] / priced).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if priced else None
    elif intent == "debtors":
        state = "due"
        customers = _largest_balances(ledger_orders(filter_by_state(orders, state), basis, start, end))
        value = totals["balance"]
    if not priced and intent in ("total", "balance", "delivered", "debtors"):
        value = None

    query = {"period": period, "state": state, "basis": basis}
    if branch_id:
        query["branch"] = branch_id
    return {
        "intent": intent, "value": value, "totals": totals, "customers": customers,
        "label": _("Payments received today") if intent == "paid" and period == "today" else LABELS[intent],
        "basis": basis, "count": count, "unpriced": unpriced,
        "start": start, "end": end, "report_url": reverse("finance", query=query),
    }
