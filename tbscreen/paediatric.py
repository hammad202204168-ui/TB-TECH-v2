"""Children under 15: a rule-based symptom and contact screen following the WHO approach (cough, fever or poor weight gain; contact with a TB patient; HIV).
There is no statistical model and no X-ray reading for this age group (computer-aided X-ray reading is not recommended by WHO under 15). The result only says how soon a doctor should evaluate the child."""
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field

POS = {"Lower": 0.15, "Intermediate": 0.5, "Higher": 0.85}


class Child(BaseModel):
    model_config = ConfigDict(extra="forbid")
    age: float = Field(..., ge=0, lt=15)
    male: Optional[bool] = None
    cough: bool = False
    fever: bool = False
    poor_weight_gain: bool = False
    contact: bool = False
    hiv: str = Field("", pattern="^(|pos|neg)$")


def level(c):
    n = int(c.cough) + int(c.fever) + int(c.poor_weight_gain)
    if n >= 2 or (n >= 1 and (c.contact or c.hiv == "pos")): return "Higher"
    if n == 1 or c.contact or c.hiv == "pos": return "Intermediate"
    return "Lower"


TX = {
"en": dict(
 imp={"Higher": "This child has symptoms that, together with the history, need a full TB evaluation by a doctor now.", "Intermediate": "This child has one TB-related symptom or a risk (contact with a TB patient or HIV). A doctor should review the child soon.", "Lower": "No TB symptoms or risk entered. TB is less likely on this screen."},
 rule="This is a rule-based screen using the WHO symptom and contact approach for children under 15. It is not a statistical model and does not read X-rays.",
 tests={"Higher": [("Chest X-ray read by a doctor", "Looks for lung and lymph-node changes in children."), ("Xpert on sputum, gastric aspirate, nasopharyngeal aspirate or stool", "Children often cannot produce sputum; ask the TB team which sample is used."), ("Tuberculin skin test or IGRA, and HIV test", "Supports the assessment; a negative test does not exclude TB."), ("Weight and growth check", "Poor weight gain is part of the screen.")],
        "Intermediate": [("Doctor review with weight and growth check", "Confirms whether the symptom or contact needs testing."), ("Chest X-ray if the doctor advises", "Recommended for close contacts under 15 together with or instead of symptom screening."), ("HIV test if status is unknown", "HIV changes TB risk and treatment.")], "Lower": []},
 prec={"Higher": ["Take the child to a health facility without delay; do not start TB or antibiotic medicines on your own.", "Keep the child away from crowded places and from people who are coughing until assessed.", "Everyone living with the child should be screened for TB.", "Give nutritious food and keep the child's weight record."],
       "Intermediate": ["Arrange a doctor's review soon and note how long each symptom lasts.", "If an adult at home has TB, make sure they take every dose of treatment.", "Keep rooms ventilated and cover coughs."], "Lower": ["Return if cough, fever or poor weight gain appears or lasts.", "Keep the child's vaccinations up to date as advised by the doctor."]},
 urgent="Seek urgent care for fast or difficult breathing, a child who is very sleepy or hard to wake, a swollen neck, back or joint with pain, fits, or coughing up blood.",
 follow={"Higher": "Doctor evaluation today or within 1-2 days.", "Intermediate": "Doctor review within 1 week.", "Lower": "No scheduled check. Return if symptoms appear."},
 factors={"contact": "Contact with a person who has TB is the strongest reason to screen a child.", "hiv": "HIV infection raises the chance of TB disease.", "cough": "Cough is one of the three WHO screening symptoms in children.", "fever": "Fever is one of the three WHO screening symptoms in children.", "poor_weight_gain": "Poor weight gain or weight loss is one of the three WHO screening symptoms in children.", "none": "None of the entered items is a known extra risk factor.", "caveat": "Children with TB often have few symptoms; a normal screen does not exclude TB."}),
"ur": dict(
 imp={"Higher": "اس بچے میں ایسی علامات ہیں جو ہسٹری کے ساتھ مل کر ڈاکٹر سے ٹی بی کے مکمل معائنے کی ضرورت بتاتی ہیں، ابھی۔", "Intermediate": "اس بچے میں ٹی بی سے متعلق ایک علامت یا خطرہ (ٹی بی کے مریض سے رابطہ یا ایچ آئی وی) ہے۔ ڈاکٹر کو جلد بچے کو دیکھنا چاہیے۔", "Lower": "ٹی بی کی کوئی علامت یا خطرہ درج نہیں۔ اس جانچ میں ٹی بی کا امکان کم ہے۔"},
 rule="یہ 15 سال سے کم بچوں کے لیے ڈبلیو ایچ او کے علامات اور رابطے کے طریقے پر مبنی اصولی جانچ ہے۔ یہ شماریاتی ماڈل نہیں اور ایکسرے نہیں پڑھتی۔",
 tests={"Higher": [("ڈاکٹر کی طرف سے سینے کا ایکسرے", "بچوں میں پھیپھڑوں اور غدود کی تبدیلیاں دیکھتا ہے۔"), ("بلغم، معدے یا ناک کے پچھلے حصے کے نمونے یا پاخانے پر ایکسپرٹ", "بچے اکثر بلغم نہیں دے سکتے؛ ٹی بی ٹیم سے پوچھیں کون سا نمونہ لیا جائے۔"), ("ٹیوبرکولن جلد کا ٹیسٹ یا آئی جی آر اے، اور ایچ آئی وی ٹیسٹ", "معائنے میں مدد دیتے ہیں؛ منفی ٹیسٹ ٹی بی کو رد نہیں کرتا۔"), ("وزن اور نشوونما کی جانچ", "وزن نہ بڑھنا جانچ کا حصہ ہے۔")],
        "Intermediate": [("ڈاکٹر کا معائنہ، وزن اور نشوونما کی جانچ کے ساتھ", "طے کرتا ہے کہ علامت یا رابطے پر ٹیسٹ ضروری ہے یا نہیں۔"), ("ڈاکٹر مشورہ دے تو سینے کا ایکسرے", "15 سال سے کم قریبی رابطے والے بچوں کے لیے علامات کی جانچ کے ساتھ یا اس کی جگہ تجویز کیا جاتا ہے۔"), ("اگر ایچ آئی وی کی حالت معلوم نہ ہو تو ایچ آئی وی ٹیسٹ", "ایچ آئی وی ٹی بی کا خطرہ اور علاج بدلتا ہے۔")], "Lower": []},
 prec={"Higher": ["بچے کو بلا تاخیر صحت مرکز لے جائیں؛ اپنی مرضی سے ٹی بی یا اینٹی بائیوٹک دوائیں شروع نہ کریں۔", "معائنے تک بچے کو بھیڑ والی جگہوں اور کھانسنے والے لوگوں سے دور رکھیں۔", "بچے کے ساتھ رہنے والے سب افراد کی ٹی بی کی جانچ کرائیں۔", "بچے کو غذائیت والا کھانا دیں اور وزن کا ریکارڈ رکھیں۔"],
       "Intermediate": ["جلد ڈاکٹر سے معائنہ کرائیں اور ہر علامت کے دورانیے کا نوٹ رکھیں۔", "اگر گھر میں کسی بالغ کو ٹی بی ہے تو یقینی بنائیں کہ وہ دوائی کی ہر خوراک لے۔", "کمروں میں ہوا کا گزر رکھیں اور کھانسی کو ڈھانپیں۔"], "Lower": ["کھانسی، بخار یا وزن نہ بڑھنا ظاہر ہو یا جاری رہے تو دوبارہ آئیں۔", "ڈاکٹر کے مشورے کے مطابق بچے کی ویکسینیں مکمل رکھیں۔"]},
 urgent="تیز یا مشکل سانس، بہت زیادہ نیند یا جگانے میں دشواری، گردن، کمر یا جوڑ پر درد کے ساتھ سوجن، دورے، یا کھانسی میں خون ہو تو فوری طبی مدد لیں۔",
 follow={"Higher": "ڈاکٹر کا معائنہ آج یا 1 سے 2 دن میں۔", "Intermediate": "ڈاکٹر کا معائنہ 1 ہفتے کے اندر۔", "Lower": "کوئی مقررہ معائنہ نہیں۔ علامات ظاہر ہوں تو رجوع کریں۔"},
 factors={"contact": "ٹی بی کے مریض سے رابطہ بچے کی جانچ کی سب سے مضبوط وجہ ہے۔", "hiv": "ایچ آئی وی ٹی بی کی بیماری کا امکان بڑھاتا ہے۔", "cough": "کھانسی بچوں میں ڈبلیو ایچ او کی تین جانچ علامات میں سے ایک ہے۔", "fever": "بخار بچوں میں ڈبلیو ایچ او کی تین جانچ علامات میں سے ایک ہے۔", "poor_weight_gain": "وزن نہ بڑھنا یا کم ہونا بچوں میں ڈبلیو ایچ او کی تین جانچ علامات میں سے ایک ہے۔", "none": "درج معلومات میں کوئی معروف اضافی خطرہ نہیں۔", "caveat": "ٹی بی والے بچوں میں اکثر علامات کم ہوتی ہیں؛ معمول کی جانچ ٹی بی کو رد نہیں کرتی۔"}),
}


def compose(c, L):
    t = TX[L]; lv = level(c); f = t["factors"]; pts = [f[k] for k, on in (("contact", c.contact), ("hiv", c.hiv == "pos"), ("cough", c.cough), ("fever", c.fever), ("poor_weight_gain", c.poor_weight_gain)) if on]
    return dict(impression=[t["imp"][lv], t["rule"]], tests=t["tests"][lv], precautions=t["prec"][lv], urgent=t["urgent"] if lv != "Lower" or c.cough or c.fever else "",), dict(followup=t["follow"][lv], factors=(pts or [f["none"]]) + [f["caveat"]])
