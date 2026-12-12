"""Synthetic dataset: 300 records (HR / healthcare / fintech) with ground truth. Seeded, reproducible."""
import json, random, sys
from datetime import date, timedelta

MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"]
SEEN_F = ["Priya","Rahul","Ananya","Karthik","Divya","Arun","Kavya","Suresh","Meena","Vikram"]      # in app gazetteer
SEEN_L = ["Sharma","Iyer","Nair","Reddy","Patel","Singh"]
UNSEEN_F = ["Harshita","Tejaswini","Mugilan","Abinaya","Dhanush","Keerthana","Lokesh","Nivetha","Pradeep","Sangeetha",
            "Tamilselvi","Yogesh","Zoya","Farhan","Gokul","Ishwarya","Jegan","Kishore","Malathi","Narmadha"]  # held out
UNSEEN_L = ["Krishnamurthy","Balasubramanian","Venkataraman","Chidambaram","Ramanathan","Srinivasan","Gopalakrishnan",
            "Muthukumar","Annamalai","Palaniswamy","Thangavel","Arumugam","Shanmugam","Natarajan","Perumal","Kandasamy"]
CITIES = ["Coimbatore","Chennai","Madurai","Salem","Erode","Tiruppur","Bengaluru","Hyderabad","Pune","Mumbai","Kochi","Trichy"]
DOMAINS = {
    "hr": (["HR lead","HR manager","plant manager","payroll clerk","software engineer","data scientist"], ["plant","office","factory"]),
    "healthcare": (["nurse","doctor","radiographer","lab technician"], ["hospital","clinic"]),
    "fintech": (["accountant","finance manager","CFO","loan officer","compliance analyst","relationship manager","branch manager"], ["branch","office"]),
}


def make(n=300, seed=42):
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        dom = ["hr", "healthcare", "fintech"][i % 3]
        roles, sites = DOMAINS[dom]
        seen = rnd.random() < 0.5
        f = rnd.choice(SEEN_F if seen else UNSEEN_F); l = rnd.choice(SEEN_L if seen else UNSEEN_L)
        name = f"{f} {l}"
        role, site, city = rnd.choice(roles), rnd.choice(sites), rnd.choice(CITIES)
        d = date(2026, 1, 5) + timedelta(days=rnd.randrange(90))
        fmt = rnd.random()
        dtxt = f"{d.day} {MONTHS[d.month-1]}" if fmt < .6 else (f"{MONTHS[d.month-1]} {d.day}" if fmt < .85 else d.isoformat())
        email = f"{f}.{l}{rnd.randrange(1,99)}@example.in".lower()
        phone = f"{rnd.choice('6789')}{rnd.randrange(1000,9999)} {rnd.randrange(10000,99999)}"
        pan = "".join(rnd.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(5)) + str(rnd.randrange(1000, 9999)) + rnd.choice("ABCDEFGHJKLMNPQRSTUVWXYZ")
        emp = f"EMP-{rnd.randrange(1000,9999)}"
        if dom == "hr":
            text = f"Summarise the complaint from {name}, {role} at the {city} {site}, filed {dtxt}. Contact: {email}, {phone}."
            direct = {"name": name, "email": email, "phone": phone}
        elif dom == "healthcare":
            text = f"Draft a follow-up note on the incident report filed by {name}, {role} at the {city} {site} on {dtxt}. Staff ID {emp}."
            direct = {"name": name, "id": emp}
        else:
            text = f"Review the dispute raised by {name}, {role} at the {city} {site} on {dtxt}. PAN {pan}, phone {phone}."
            direct = {"name": name, "id": pan, "phone": phone}
        out.append({"id": i, "domain": dom, "text": text, "name_seen": seen, "role": role, "city": city,
                    "site": site, "date_text": dtxt, "direct": direct})
    return out


if __name__ == "__main__":
    recs = make()
    with open(sys.argv[1] if len(sys.argv) > 1 else "bench/dataset.jsonl", "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {len(recs)} records")
