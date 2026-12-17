"""Generate the 600 labelled synthetic tickets in data/sample_tickets.csv.

Layout: 200 English, 200 Hindi (100 Devanagari + 100 romanised Hinglish),
200 Bangla (100 Bengali script + 100 romanised Banglish). Within each group the
five categories are equally represented.

Tickets are built from hand-written sentences, a greeting and an urgency
closing line. The urgency label is chosen first and the closing line is picked
to match it, so label and wording agree. Security incidents that involve a
takeover, ransomware or unknown transactions are always "urgent"; phishing and
unknown-device tickets are "high".

The Hindi and Bangla wording should be reviewed by a native speaker
(see docs/dataset_review.md) before the final release.

Run:  python scripts/generate_dataset.py
"""
from __future__ import annotations

import csv
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "sample_tickets.csv"
SEED = 20261130

PLANS = ["Basic", "Pro", "Business"]
AMOUNTS = ["499", "799", "999", "1499", "2999", "4999"]
APPS = ["Android", "iPhone", "Windows"]

# --- Sentences -------------------------------------------------------------
# For every variant: category -> list of (sentence, forced_urgency or None).
# "{plan}", "{amt}" and "{app}" are filled in at generation time.

CONTENT = {
    "en": {
        "script": "latin", "romanised": False, "count": 40,
        "greetings": ["", "Hello,", "Hi team,", "Hello support,"],
        "issues": {
            "billing": [
                ("I was charged twice for my {plan} subscription this month.", None),
                ("The invoice shows Rs {amt} but my plan costs less than that.", None),
                ("My refund of Rs {amt} has not arrived yet.", None),
                ("Please send me the GST invoice for last month's payment.", None),
                ("Rs {amt} was deducted from my bank but the order still shows unpaid.", None),
                ("I want to cancel auto-renewal and get a refund.", None),
            ],
            "technical": [
                ("The {app} app crashes every time I open the reports page.", None),
                ("The dashboard keeps loading and never shows any data.", None),
                ("I get error 500 when I upload a file.", None),
                ("Sync between the mobile app and the website has stopped working.", None),
                ("Exporting to Excel gives me an empty file.", None),
                ("The pages have been very slow since the last update.", None),
            ],
            "security_incident": [
                ("I think my account was hacked, I can see logins from another city.", "urgent"),
                ("All our files are encrypted and there is a ransom note asking for bitcoin.", "urgent"),
                ("Someone changed my password and email without my permission.", "urgent"),
                ("I got a phishing email that looked like it came from your company and I clicked the link.", "high"),
                ("My account shows transactions that I did not make.", "urgent"),
                ("An unknown device is logged in to my account.", "high"),
            ],
            "account": [
                ("I forgot my password and the reset link is not arriving.", None),
                ("Please change the email address on my account.", None),
                ("I want to add a new user to our company account.", None),
                ("My account is locked after too many login attempts.", None),
                ("Please update the company name on my profile.", None),
                ("How can I close my account?", None),
            ],
            "other": [
                ("Do you have an office in Kolkata that I can visit?", None),
                ("I would like to give feedback about your support team.", None),
                ("Can you send me details of your partner programme?", None),
                ("What are your working hours on public holidays?", None),
                ("Do you offer training for staff?", None),
                ("Please send me a brochure about your services.", None),
            ],
        },
        "closings": {
            "low": ["No hurry, reply when you have time.", "This is not urgent.", "Whenever you get a chance is fine."],
            "medium": ["Please reply within a day or two.", "I need this sorted this week.", "Please have a look soon."],
            "high": ["This is affecting our work, please help soon.", "Our customers are waiting, please reply today.", "This is quite important, please look at it today."],
            "urgent": ["This is urgent, please respond immediately!", "Please treat this as an emergency.", "We are losing money every minute."],
        },
    },
    "hi_native": {
        "script": "devanagari", "romanised": False, "count": 20,
        "greetings": ["", "नमस्ते,", "नमस्कार,", "सपोर्ट टीम, नमस्ते,"],
        "issues": {
            "billing": [
                ("इस महीने मेरे {plan} सब्सक्रिप्शन का पैसा दो बार कट गया है।", None),
                ("इनवॉइस में ₹{amt} दिख रहा है लेकिन मेरा प्लान इससे सस्ता है।", None),
                ("मेरा ₹{amt} का रिफंड अभी तक नहीं आया है।", None),
                ("कृपया पिछले महीने के भुगतान का जीएसटी इनवॉइस भेज दें।", None),
                ("बैंक से ₹{amt} कट गए लेकिन ऑर्डर में भुगतान बाकी दिख रहा है।", None),
                ("मैं ऑटो-रिन्यूअल बंद करना चाहता हूँ और रिफंड चाहिए।", None),
            ],
            "technical": [
                ("{app} ऐप रिपोर्ट पेज खोलते ही बंद हो जाता है।", None),
                ("डैशबोर्ड बस लोड होता रहता है, कोई डेटा नहीं दिखता।", None),
                ("फ़ाइल अपलोड करने पर error 500 आ रहा है।", None),
                ("मोबाइल ऐप और वेबसाइट के बीच सिंक होना बंद हो गया है।", None),
                ("एक्सेल में एक्सपोर्ट करने पर खाली फ़ाइल बनती है।", None),
                ("पिछले अपडेट के बाद पेज बहुत धीमे चल रहे हैं।", None),
            ],
            "security_incident": [
                ("मुझे लगता है मेरा अकाउंट हैक हो गया है, दूसरे शहर से लॉगिन दिख रहे हैं।", "urgent"),
                ("हमारी सारी फ़ाइलें एन्क्रिप्ट हो गई हैं और बिटकॉइन माँगने वाला रैंसम नोट आया है।", "urgent"),
                ("किसी ने मेरी अनुमति के बिना पासवर्ड और ईमेल बदल दिया है।", "urgent"),
                ("मुझे आपकी कंपनी के नाम से एक फ़िशिंग ईमेल मिला और मैंने उसका लिंक खोल दिया।", "high"),
                ("मेरे अकाउंट में ऐसे लेन-देन दिख रहे हैं जो मैंने नहीं किए।", "urgent"),
                ("मेरे अकाउंट में कोई अनजान डिवाइस लॉगिन है।", "high"),
            ],
            "account": [
                ("मैं पासवर्ड भूल गया हूँ और रीसेट लिंक नहीं आ रहा।", None),
                ("कृपया मेरे अकाउंट का ईमेल पता बदल दें।", None),
                ("मुझे अपनी कंपनी के अकाउंट में नया यूज़र जोड़ना है।", None),
                ("कई बार गलत लॉगिन करने से मेरा अकाउंट लॉक हो गया है।", None),
                ("कृपया मेरी प्रोफ़ाइल में कंपनी का नाम अपडेट कर दें।", None),
                ("मैं अपना अकाउंट कैसे बंद कर सकता हूँ?", None),
            ],
            "other": [
                ("क्या कोलकाता में आपका ऑफ़िस है जहाँ मैं आ सकूँ?", None),
                ("मैं आपकी सपोर्ट टीम के बारे में फ़ीडबैक देना चाहता हूँ।", None),
                ("क्या आप अपने पार्टनर प्रोग्राम की जानकारी भेज सकते हैं?", None),
                ("छुट्टियों के दिन आपके काम का समय क्या रहता है?", None),
                ("क्या आप स्टाफ़ के लिए ट्रेनिंग देते हैं?", None),
                ("कृपया अपनी सेवाओं का ब्रोशर भेज दें।", None),
            ],
        },
        "closings": {
            "low": ["कोई जल्दी नहीं है, जब समय मिले जवाब दें।", "यह ज़रूरी नहीं है।", "फ़ुर्सत में देख लीजिए।"],
            "medium": ["कृपया एक-दो दिन में जवाब दें।", "यह इस हफ़्ते तक ठीक हो जाए तो अच्छा रहेगा।", "कृपया जल्दी देख लें।"],
            "high": ["इससे हमारा काम रुक रहा है, कृपया जल्दी मदद करें।", "हमारे ग्राहक इंतज़ार कर रहे हैं, कृपया आज ही जवाब दें।", "यह काफ़ी ज़रूरी है, आज ही देखिए।"],
            "urgent": ["यह बहुत ज़रूरी है, तुरंत जवाब दीजिए!", "कृपया इसे इमरजेंसी समझें।", "हर मिनट हमारा नुकसान हो रहा है।"],
        },
    },
    "hi_roman": {
        "script": "latin", "romanised": True, "count": 20,
        "greetings": ["", "Namaste,", "Hello support team,", "Namaskar,"],
        "issues": {
            "billing": [
                ("Is mahine mere {plan} subscription ka paisa do baar kat gaya hai.", None),
                ("Invoice mein Rs {amt} dikh raha hai lekin mera plan isse sasta hai.", None),
                ("Mera Rs {amt} ka refund abhi tak nahi aaya.", None),
                ("Pichle mahine ke payment ka GST invoice bhej dijiye.", None),
                ("Bank se Rs {amt} kat gaye lekin order mein payment baaki dikh raha hai.", None),
                ("Main auto-renewal band karna chahta hoon aur refund chahiye.", None),
            ],
            "technical": [
                ("{app} app report page kholte hi band ho jata hai.", None),
                ("Dashboard bas load hota rehta hai, koi data nahi dikhta.", None),
                ("File upload karne par error 500 aa raha hai.", None),
                ("Mobile app aur website ke beech sync band ho gaya hai.", None),
                ("Excel mein export karne par khali file banti hai.", None),
                ("Pichle update ke baad pages bahut slow chal rahe hain.", None),
            ],
            "security_incident": [
                ("Mujhe lagta hai mera account hack ho gaya hai, doosre shehar se login dikh rahe hain.", "urgent"),
                ("Hamari saari files encrypt ho gayi hain aur bitcoin maangne wala ransom note aaya hai.", "urgent"),
                ("Kisi ne meri permission ke bina password aur email badal diya hai.", "urgent"),
                ("Mujhe aapki company ke naam se ek phishing email mila aur maine link khol diya.", "high"),
                ("Mere account mein aise transactions dikh rahe hain jo maine nahi kiye.", "urgent"),
                ("Mere account mein koi anjaan device login hai.", "high"),
            ],
            "account": [
                ("Main password bhool gaya hoon aur reset link nahi aa raha.", None),
                ("Please mere account ka email address badal dijiye.", None),
                ("Mujhe apni company ke account mein naya user add karna hai.", None),
                ("Kai baar galat login karne se mera account lock ho gaya hai.", None),
                ("Please meri profile mein company ka naam update kar dijiye.", None),
                ("Main apna account kaise band kar sakta hoon?", None),
            ],
            "other": [
                ("Kya Kolkata mein aapka office hai jahan main aa sakoon?", None),
                ("Main aapki support team ke baare mein feedback dena chahta hoon.", None),
                ("Kya aap apne partner programme ki jaankari bhej sakte hain?", None),
                ("Chhutti ke din aapke kaam ka time kya rehta hai?", None),
                ("Kya aap staff ke liye training dete hain?", None),
                ("Please apni services ka brochure bhej dijiye.", None),
            ],
        },
        "closings": {
            "low": ["Koi jaldi nahi hai, jab time mile reply kijiye.", "Yeh zaroori nahi hai.", "Fursat mein dekh lijiye."],
            "medium": ["Please ek-do din mein reply kijiye.", "Yeh is hafte tak ho jaye to accha rahega.", "Jaldi dekh lijiye please."],
            "high": ["Isse hamara kaam ruk raha hai, please jaldi madad kijiye.", "Hamare customers wait kar rahe hain, aaj hi reply kijiye.", "Yeh kaafi zaroori hai, aaj hi dekhiye."],
            "urgent": ["Yeh bahut urgent hai, turant reply kijiye!", "Please ise emergency samjhiye.", "Har minute hamara nuksaan ho raha hai."],
        },
    },
    "bn_native": {
        "script": "bengali", "romanised": False, "count": 20,
        "greetings": ["", "নমস্কার,", "হ্যালো সাপোর্ট,", "সাপোর্ট টিমকে নমস্কার,"],
        "issues": {
            "billing": [
                ("এই মাসে আমার {plan} সাবস্ক্রিপশনের টাকা দুইবার কেটে নিয়েছে।", None),
                ("ইনভয়েসে ₹{amt} দেখাচ্ছে কিন্তু আমার প্ল্যান এর চেয়ে সস্তা।", None),
                ("আমার ₹{amt} রিফান্ড এখনও আসেনি।", None),
                ("দয়া করে গত মাসের পেমেন্টের জিএসটি ইনভয়েস পাঠিয়ে দিন।", None),
                ("ব্যাংক থেকে ₹{amt} কেটে নিয়েছে কিন্তু অর্ডারে পেমেন্ট বাকি দেখাচ্ছে।", None),
                ("আমি অটো-রিনিউয়াল বন্ধ করতে চাই এবং রিফান্ড চাই।", None),
            ],
            "technical": [
                ("{app} অ্যাপ রিপোর্ট পেজ খুললেই বন্ধ হয়ে যায়।", None),
                ("ড্যাশবোর্ড শুধু লোড হতেই থাকে, কোনো ডেটা দেখা যায় না।", None),
                ("ফাইল আপলোড করতে গেলে error 500 আসছে।", None),
                ("মোবাইল অ্যাপ আর ওয়েবসাইটের মধ্যে সিঙ্ক বন্ধ হয়ে গেছে।", None),
                ("এক্সেলে এক্সপোর্ট করলে ফাঁকা ফাইল তৈরি হচ্ছে।", None),
                ("গত আপডেটের পর থেকে পেজগুলো খুব ধীর চলছে।", None),
            ],
            "security_incident": [
                ("আমার মনে হচ্ছে আমার অ্যাকাউন্ট হ্যাক হয়েছে, অন্য শহর থেকে লগইন দেখাচ্ছে।", "urgent"),
                ("আমাদের সব ফাইল এনক্রিপ্ট হয়ে গেছে এবং বিটকয়েন চেয়ে একটি র‍্যানসম নোট এসেছে।", "urgent"),
                ("কেউ আমার অনুমতি ছাড়াই পাসওয়ার্ড আর ইমেল বদলে দিয়েছে।", "urgent"),
                ("আপনাদের কোম্পানির নামে একটি ফিশিং ইমেল পেয়েছি এবং আমি লিংকে ক্লিক করে ফেলেছি।", "high"),
                ("আমার অ্যাকাউন্টে এমন লেনদেন দেখা যাচ্ছে যা আমি করিনি।", "urgent"),
                ("আমার অ্যাকাউন্টে একটি অচেনা ডিভাইস লগইন করা আছে।", "high"),
            ],
            "account": [
                ("আমি পাসওয়ার্ড ভুলে গেছি এবং রিসেট লিংক আসছে না।", None),
                ("দয়া করে আমার অ্যাকাউন্টের ইমেল ঠিকানা বদলে দিন।", None),
                ("আমার কোম্পানির অ্যাকাউন্টে একজন নতুন ইউজার যোগ করতে চাই।", None),
                ("বারবার ভুল লগইন করায় আমার অ্যাকাউন্ট লক হয়ে গেছে।", None),
                ("দয়া করে আমার প্রোফাইলে কোম্পানির নাম আপডেট করে দিন।", None),
                ("আমি কীভাবে আমার অ্যাকাউন্ট বন্ধ করতে পারি?", None),
            ],
            "other": [
                ("কলকাতায় কি আপনাদের অফিস আছে যেখানে আমি যেতে পারি?", None),
                ("আমি আপনাদের সাপোর্ট টিম সম্পর্কে মতামত জানাতে চাই।", None),
                ("আপনাদের পার্টনার প্রোগ্রামের তথ্য কি পাঠাতে পারবেন?", None),
                ("ছুটির দিনে আপনাদের কাজের সময় কী থাকে?", None),
                ("আপনারা কি কর্মীদের জন্য প্রশিক্ষণ দেন?", None),
                ("দয়া করে আপনাদের সেবার ব্রোশিওর পাঠিয়ে দিন।", None),
            ],
        },
        "closings": {
            "low": ["কোনো তাড়া নেই, সময় পেলে উত্তর দেবেন।", "এটা জরুরি নয়।", "সময় হলে দেখে নেবেন।"],
            "medium": ["দয়া করে এক-দুই দিনের মধ্যে উত্তর দিন।", "এই সপ্তাহের মধ্যে হয়ে গেলে ভালো হয়।", "একটু তাড়াতাড়ি দেখে নেবেন।"],
            "high": ["এতে আমাদের কাজ আটকে যাচ্ছে, দয়া করে তাড়াতাড়ি সাহায্য করুন।", "আমাদের গ্রাহকরা অপেক্ষা করছেন, আজই উত্তর দিন।", "এটা বেশ জরুরি, আজই দেখুন।"],
            "urgent": ["এটা খুব জরুরি, এখনই উত্তর দিন!", "দয়া করে এটাকে ইমার্জেন্সি মনে করুন।", "প্রতি মিনিটে আমাদের ক্ষতি হচ্ছে।"],
        },
    },
    "bn_roman": {
        "script": "latin", "romanised": True, "count": 20,
        "greetings": ["", "Nomoshkar,", "Hello support,", "Support team ke nomoshkar,"],
        "issues": {
            "billing": [
                ("Ei mashe amar {plan} subscription er taka duibar kete niyeche.", None),
                ("Invoice e Rs {amt} dekhacche kintu amar plan er cheye sasta.", None),
                ("Amar Rs {amt} refund ekhono ashe ni.", None),
                ("Doya kore gato masher payment er GST invoice pathiye din.", None),
                ("Bank theke Rs {amt} kete niyeche kintu order e payment baki dekhacche.", None),
                ("Ami auto-renewal bondho korte chai ar refund chai.", None),
            ],
            "technical": [
                ("{app} app report page khulle i bondho hoye jay.", None),
                ("Dashboard shudhu load hote thake, kono data dekha jay na.", None),
                ("File upload korte gele error 500 ashche.", None),
                ("Mobile app ar website er moddhe sync bondho hoye geche.", None),
                ("Excel e export korle faka file toiri hocche.", None),
                ("Gato update er por theke page gulo khub dhire cholche.", None),
            ],
            "security_incident": [
                ("Amar mone hocche amar account hack hoyeche, onno shohor theke login dekhacche.", "urgent"),
                ("Amader shob file encrypt hoye geche ar bitcoin chaye ekta ransom note esheche.", "urgent"),
                ("Keu amar onumoti chhara password ar email bodle diyeche.", "urgent"),
                ("Apnader company'r naame ekta phishing email peyechi ar ami link e click kore felechi.", "high"),
                ("Amar account e emon lenden dekha jacche ja ami kori ni.", "urgent"),
                ("Amar account e ekta ochena device login kora ache.", "high"),
            ],
            "account": [
                ("Ami password bhule giyechi ar reset link ashche na.", None),
                ("Doya kore amar account er email address bodle din.", None),
                ("Amar company'r account e notun user add korte chai.", None),
                ("Barbar bhul login korar jonno amar account lock hoye geche.", None),
                ("Doya kore amar profile e company'r naam update kore din.", None),
                ("Ami kibhabe amar account bondho korte pari?", None),
            ],
            "other": [
                ("Kolkata te ki apnader office ache jekhane ami jete pari?", None),
                ("Ami apnader support team shomporke motamot janate chai.", None),
                ("Apnader partner programme er tothyo ki pathate parben?", None),
                ("Chhutir diney apnader kajer shomoy ki thake?", None),
                ("Apnara ki kormider jonno training den?", None),
                ("Doya kore apnader seba'r brochure pathiye din.", None),
            ],
        },
        "closings": {
            "low": ["Kono tara nei, somoy pele uttor diben.", "Eta joruri noy.", "Somoy hole dekhe nien."],
            "medium": ["Doya kore ek-dui diner moddhe uttor din.", "Ei saptaher moddhe hoye gele bhalo hoy.", "Ektu taratari dekhe nien."],
            "high": ["Ete amader kaj atke jacche, doya kore taratari sahajyo korun.", "Amader grahokra opekkha korchen, aajoi uttor din.", "Eta besh joruri, aajoi dekhun."],
            "urgent": ["Eta khub joruri, ekhoni uttor din!", "Doya kore eta ke emergency mone korun.", "Proti minute amader khoti hocche."],
        },
    },
}

LANGUAGE_OF = {"en": "en", "hi_native": "hi", "hi_roman": "hi", "bn_native": "bn", "bn_roman": "bn"}
CATEGORIES = ["billing", "technical", "security_incident", "account", "other"]
URGENCY_CHOICES = ["low", "medium", "high", "urgent"]
URGENCY_WEIGHTS = [25, 30, 25, 20]


def roughen(text: str, rng: random.Random) -> str:
    """Make romanised text look like real chat: often lower-case, sometimes no final full stop."""
    if rng.random() < 0.5:
        text = text.lower()
    if rng.random() < 0.3:
        text = text.rstrip(".!")
    return text


def build_ticket(variant: str, category: str, rng: random.Random) -> tuple[str, str]:
    spec = CONTENT[variant]
    sentence, forced = rng.choice(spec["issues"][category])
    urgency = forced or rng.choices(URGENCY_CHOICES, URGENCY_WEIGHTS)[0]
    closing = rng.choice(spec["closings"][urgency])
    greeting = rng.choice(spec["greetings"])
    sentence = sentence.format(plan=rng.choice(PLANS), amt=rng.choice(AMOUNTS), app=rng.choice(APPS))
    text = " ".join(part for part in (greeting, sentence, closing) if part)
    if spec["romanised"]:
        text = roughen(text, rng)
    return text, urgency


def generate() -> list[dict]:
    rng = random.Random(SEED)
    rows: list[dict] = []
    seen: set[str] = set()
    for variant, spec in CONTENT.items():
        per_category = spec["count"]
        for category in CATEGORIES:
            made = 0
            attempts = 0
            while made < per_category:
                attempts += 1
                if attempts > 5000:
                    raise RuntimeError(f"Not enough unique wording for {variant}/{category}")
                text, urgency = build_ticket(variant, category, rng)
                if text in seen:
                    continue
                seen.add(text)
                rows.append(
                    {
                        "text": text,
                        "language": LANGUAGE_OF[variant],
                        "script": spec["script"],
                        "romanised": "yes" if spec["romanised"] else "no",
                        "category": category,
                        "urgency": urgency,
                    }
                )
                made += 1
    rng.shuffle(rows)
    for i, row in enumerate(rows, start=1):
        row["id"] = i
    return rows


def main() -> None:
    rows = generate()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fields = ["id", "text", "language", "script", "romanised", "category", "urgency"]
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} tickets to {OUT}")


if __name__ == "__main__":
    main()
