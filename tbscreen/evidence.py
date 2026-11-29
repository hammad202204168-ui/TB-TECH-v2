"""Evidence panel: short paraphrases of published guidance, each with its source link, shown only where it applies to the result.
Only statements checked against the source are listed here. Add new entries with the source and the date you read it. This module never changes a result."""
WHO_SCREEN = ("WHO TB Knowledge Sharing Platform: TB screening and ruling out TB disease", "https://tbksp.who.int/en/node/39")
WHO_CAD = ("WHO policy statement on computer-aided detection software for TB screening (2025)", "https://www.who.int/publications/i/item/9789240110373")
REV_AI = ("Review: AI in the diagnosis and management of pulmonary TB (Dove Press)", "https://www.dovepress.com/artificial-intelligence-in-the-diagnosis-and-management-of-pulmonary-t-peer-reviewed-fulltext-article-TCRM")
INDIA = ("Implementing a chest X-ray AI tool for TB screening in India: lessons learned", "https://pmc.ncbi.nlm.nih.gov/articles/PMC10703224")
CID = ("CAD in household contacts of rifampicin-resistant TB patients (Clin Infect Dis 2025)", "https://academic.oup.com/cid/article/80/3/626/7925268")
JTD = ("Meta-analysis of AI software for TB on chest X-ray (J Thorac Dis)", "https://jtd.amegroups.org/article/view/100658/html")
UPD = ("Vendor summary of a PLOS Digital Health study on CAD software versions (qure.ai page)", "https://qure.ai/evidence/updated-ai-chest-x-ray-tools-outperform-prior-versions-and-meet-who-tb-triage-targets")
WHO_UN = ("WHO: TB screening for people with undernutrition and structural risk factors", "https://tbksp.who.int/en/node/3180")
SHORT = ("Limitations of public chest radiography datasets (arXiv 2509.15107)", "https://arxiv.org/pdf/2509.15107")

E = {
 "cad": dict(src=WHO_CAD, en="WHO recommends computer-aided detection (CAD) software to read digital chest X-rays for TB screening in people aged 15 years and older. It is not yet recommended for children under 15.",
             ur="ڈبلیو ایچ او 15 سال اور اس سے بڑی عمر کے افراد میں ٹی بی کی جانچ کے لیے ڈیجیٹل سینے کے ایکسرے پڑھنے والے کمپیوٹر سافٹ ویئر (CAD) کی سفارش کرتا ہے۔ 15 سال سے کم بچوں کے لیے ابھی سفارش نہیں۔"),
 "local": dict(src=INDIA, en="In a field programme the software's default cut-off was used without local tuning. Check and set the cut-off on your own patients before relying on the X-ray result (Validation tab).",
               ur="ایک میدانی پروگرام میں سافٹ ویئر کا ڈیفالٹ کٹ آف مقامی جانچ کے بغیر استعمال ہوا۔ ایکسرے نتیجے پر انحصار سے پہلے اپنے مریضوں پر کٹ آف جانچیں اور طے کریں (ویلیڈیشن ٹیب)۔"),
 "fp": dict(src=REV_AI, en="A review reports that in real-world use AI screening tools produced false positives in roughly 5% to 20% of people, so a flagged result needs laboratory confirmation.",
            ur="ایک جائزے کے مطابق عملی استعمال میں اے آئی جانچ کے اوزار تقریباً 5 سے 20 فیصد افراد میں غلط مثبت نتیجہ دیتے ہیں، اس لیے نشان زد نتیجے کی لیبارٹری سے تصدیق ضروری ہے۔"),
 "shortcut": dict(src=SHORT, en="Models trained on public chest X-ray collections can learn which collection a picture came from instead of the disease, so accuracy on a new hospital's pictures can be lower.",
                  ur="عوامی ایکسرے مجموعوں پر تربیت یافتہ ماڈل بیماری کے بجائے یہ سیکھ سکتے ہیں کہ تصویر کس مجموعے کی ہے، اس لیے نئے اسپتال کی تصویروں پر درستگی کم ہو سکتی ہے۔"),
 "crp_hiv": dict(src=WHO_SCREEN, en="For adults and adolescents with HIV, WHO says CRP can be used as a screening test, with a cut-off of above 5 mg/L (conditional recommendation, low certainty). It works best in outpatients who are not on ART.",
                 ur="ایچ آئی وی والے بالغوں اور نوجوانوں میں ڈبلیو ایچ او کے مطابق سی آر پی کو جانچ کے ٹیسٹ کے طور پر 5 mg/L سے اوپر کے کٹ آف کے ساتھ استعمال کیا جا سکتا ہے (مشروط سفارش، کم یقین)۔ یہ ان بیرونی مریضوں میں بہتر ہے جو اے آر ٹی پر نہیں۔"),
 "hiv_symptoms": dict(src=WHO_SCREEN, en="For adults and adolescents with HIV, WHO strongly recommends the four-symptom screen (current cough, fever, weight loss, night sweats), whether or not they are on ART. Anyone with a symptom needs TB evaluation.",
                      ur="ایچ آئی وی والے بالغوں اور نوجوانوں کے لیے ڈبلیو ایچ او چار علامات کی جانچ (موجودہ کھانسی، بخار، وزن میں کمی، رات کا پسینہ) کی مضبوط سفارش کرتا ہے، چاہے وہ اے آر ٹی پر ہوں یا نہ ہوں۔ کسی بھی علامت پر ٹی بی کا معائنہ ضروری ہے۔"),
 "mwrd": dict(src=WHO_SCREEN, en="WHO-recommended molecular tests such as Xpert have high specificity for TB but lower sensitivity when used for screening than for diagnosis, so a negative result does not fully exclude TB if symptoms continue.",
              ur="ڈبلیو ایچ او کے تجویز کردہ مالیکیولر ٹیسٹ (جیسے ایکسپرٹ) کی ٹی بی کے لیے مخصوصیت زیادہ ہے مگر جانچ میں حساسیت تشخیص کے مقابلے میں کم ہوتی ہے، اس لیے علامات جاری رہیں تو منفی نتیجہ ٹی بی کو مکمل رد نہیں کرتا۔"),
 "child": dict(src=WHO_SCREEN, en="For close contacts under 15 years, WHO strongly recommends screening with any one of cough, fever or poor weight gain, or with a chest X-ray, or both. A child with any of these needs a full evaluation.",
               ur="15 سال سے کم عمر قریبی رابطے والے بچوں کے لیے ڈبلیو ایچ او کھانسی، بخار یا وزن نہ بڑھنے میں سے کسی ایک علامت، یا سینے کے ایکسرے، یا دونوں سے جانچ کی مضبوط سفارش کرتا ہے۔ ان میں سے کسی علامت پر مکمل معائنہ ضروری ہے۔"),

 "contact": dict(src=CID, en="In a study of household contacts of people with rifampicin-resistant TB, X-ray software found TB that was already present fairly well, but it was poor at predicting who would develop TB later. A normal screen does not replace follow-up of household contacts or a clinician's decision about preventive treatment.",
                 ur="رفیمپیسن مزاحم ٹی بی کے مریضوں کے گھریلو رابطوں کی ایک تحقیق میں ایکسرے سافٹ ویئر نے پہلے سے موجود ٹی بی کافی حد تک پکڑی، مگر یہ بتانے میں کمزور رہا کہ بعد میں کس کو ٹی بی ہو گی۔ نارمل جانچ گھریلو رابطوں کی فالو اپ یا احتیاطی علاج کے بارے میں معالج کے فیصلے کا متبادل نہیں۔"),
 "tpp": dict(src=JTD, en="A meta-analysis of five AI chest X-ray products found that none reached the WHO target of 90% sensitivity with 70% specificity in pooled data; at 90% sensitivity specificity was about 60% to 64% for three products. Check the numbers on your own patients (Validation tab).",
             ur="پانچ اے آئی ایکسرے مصنوعات کے میٹا تجزیے میں مجموعی ڈیٹا پر کوئی بھی ڈبلیو ایچ او کے ہدف (90 فیصد حساسیت کے ساتھ 70 فیصد مخصوصیت) تک نہیں پہنچی؛ تین مصنوعات میں 90 فیصد حساسیت پر مخصوصیت تقریباً 60 سے 64 فیصد تھی۔ اپنے مریضوں پر اعداد خود جانچیں (ویلیڈیشن ٹیب)۔"),
 "update": dict(src=UPD, en="In one vendor-reported evaluation, newer versions of two X-ray software products performed better than older ones, so a software or model update can change accuracy. Re-check on local data after any update.",
                ur="ایک کمپنی کی رپورٹ کردہ جانچ میں دو ایکسرے سافٹ ویئرز کے نئے ورژن پرانوں سے بہتر نکلے، یعنی سافٹ ویئر یا ماڈل اپڈیٹ سے درستی بدل سکتی ہے۔ ہر اپڈیٹ کے بعد مقامی ڈیٹا پر دوبارہ جانچ کریں۔"),
 "undernut": dict(src=WHO_UN, en="WHO recommends systematic TB screening for people with undernutrition: a lower body mass index is linked to a higher chance of TB. Undernutrition alone does not make someone eligible for preventive treatment.",
                  ur="ڈبلیو ایچ او غذائی کمی کے شکار افراد میں منظم ٹی بی جانچ کی سفارش کرتا ہے: کم باڈی ماس انڈیکس میں ٹی بی کا امکان زیادہ ہوتا ہے۔ صرف غذائی کمی احتیاطی علاج کے لیے اہلیت نہیں بناتی۔"),
}


def for_result(*, xray=False, crp_hiv=False, hiv_sym=False, xpert=False, child=False, contact=False, undernutrition=False):
    keys = ((["cad", "local", "tpp", "update", "fp", "shortcut"] if xray else ["fp"]) if not child else []) + (["crp_hiv"] if crp_hiv else []) + (["hiv_symptoms"] if hiv_sym else []) + (["mwrd"] if xpert else []) + (["child"] if child else []) + (["contact"] if contact and not child else []) + (["undernut"] if undernutrition else [])
    seen, out = set(), {"en": [], "ur": []}
    for k in keys:
        if k in seen: continue
        seen.add(k); e = E[k]
        for L in ("en", "ur"): out[L].append(dict(text=e[L], source=e["src"][0], url=e["src"][1]))
    return out
