"""Direct-identifier detection: Microsoft Presidio + custom Indian-context recognisers."""
import os
from functools import lru_cache
from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider

ENTITIES = ["PERSON", "EMAIL_ADDRESS", "LOCATION", "PHONE_NUMBER", "CREDIT_CARD",
            "IP_ADDRESS", "IN_PHONE", "AADHAAR", "PAN", "EMPLOYEE_ID"]
LABELS = {"PERSON": "PERSON", "EMAIL_ADDRESS": "EMAIL", "LOCATION": "LOCATION",
          "PHONE_NUMBER": "PHONE", "IN_PHONE": "PHONE", "CREDIT_CARD": "CARD",
          "IP_ADDRESS": "IP", "AADHAAR": "AADHAAR", "PAN": "PAN", "EMPLOYEE_ID": "EMPLOYEE_ID"}
MIN_SCORE = 0.5
NAMES = """Priya Rahul Ananya Karthik Arun Aravind Divya Deepak Kavya Lakshmi Meena Mohan Nandini Naveen Neha
Pooja Prakash Rajesh Ramesh Ravi Rohit Sanjay Sneha Sridhar Suresh Surya Swathi Vijay Vikram Vinoth Yuvaraj
Thirumalaivasan Anjali Aditya Amit Anil Arjun Bharath Charan Dinesh Gayathri Harini Harish Ishaan Jayanth
Kiran Kumar Madhavan Manoj Mahesh Nikhil Pavithra Preethi Rekha Sandhya Saravanan Shalini Shruti Sowmya
Subramanian Sundar Tamil Varun Vignesh Vimal Yash Anitha Bala Chandran Elango Ganesh Hari Janani Kalpana
Mani Nithya Pranav Revathi Sathish Selvam Tharun Uma Venkat Vasanth Sharma Iyer Nair Reddy Patel Singh"""


@lru_cache(maxsize=1)
def analyzer() -> AnalyzerEngine:
    model = os.getenv("SPACY_MODEL", "en_core_web_sm")
    nlp = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy", "models": [{"lang_code": "en", "model_name": model}]}).create_engine()
    reg = RecognizerRegistry()
    reg.load_predefined_recognizers(nlp_engine=nlp)
    custom = {
        "IN_PHONE": (r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)", 0.65),
        "AADHAAR": (r"(?<!\d)[2-9]\d{3}\s?\d{4}\s?\d{4}(?!\d)", 0.7),
        "PAN": (r"\b[A-Z]{5}\d{4}[A-Z]\b", 0.85),
        "EMPLOYEE_ID": (r"\b(?:EMP|EID)[-_ ]?\d{3,8}\b", 0.8),
    }
    for ent, (rx, score) in custom.items():
        reg.add_recognizer(PatternRecognizer(supported_entity=ent, patterns=[Pattern(ent.lower(), rx, score)]))
    # Small spaCy models miss many Indian names; a gazetteer lifts recall (extend names.txt for more)
    names = [n.strip() for n in NAMES.split() if n.strip()]
    reg.add_recognizer(PatternRecognizer(supported_entity="PERSON", deny_list=names, deny_list_score=0.6))
    return AnalyzerEngine(nlp_engine=nlp, registry=reg, supported_languages=["en"])


def detect(text: str) -> list[tuple[int, int, str]]:
    """Return (start, end, label) for direct identifiers."""
    res = analyzer().analyze(text=text, language="en", entities=ENTITIES, score_threshold=MIN_SCORE)
    return [(r.start, r.end, LABELS[r.entity_type]) for r in res]
