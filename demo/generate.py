"""Write the SYNTHETIC demonstration data and its answer key. All people and events are invented.

    python3 demo/generate.py

The answer key is for evaluation only and is never loaded into the application.
"""

import csv
import json
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent

# Planted recurring problems: the same underlying issue, worded differently, often across services.
PATTERNS = {
    "conflicting_requirements": [
        ("Permit applications", "The website listed two documents for my fence permit but the counter clerk demanded a third one."),
        ("Permit applications", "I brought everything on the online checklist and was told the list is out of date."),
        ("Housing services", "The housing portal said a pay stub was enough, but the officer insisted on a tax return."),
        ("Housing services", "Phone staff and office staff told me completely different things about what proof of residence counts."),
        ("Utility services", "The printed leaflet and the web page disagree about which ID is needed to open a water account."),
        ("Permit applications", "My contractor was given one set of requirements and I was given another for the same job."),
        ("Municipal administration", "For the street vendor licence, the form asks for insurance that the instructions never mention."),
        ("Housing services", "I was turned away twice because the requirements I had read were not the ones the desk was using."),
        ("Utility services", "The email said bring a lease; at the counter they said a lease is not accepted."),
        ("Public information", "The call centre read me a requirements list that does not match what is posted in the lobby."),
    ],
    "no_status_updates": [
        ("Permit applications", "I submitted my renovation permit six weeks ago and have no idea whether anyone has looked at it."),
        ("Housing services", "There is no way to check where my housing application is. I just wait."),
        ("Utility services", "After reporting the broken meter I heard nothing, so I called three times to ask what was happening."),
        ("Municipal administration", "My records request vanished into silence for a month with no acknowledgement."),
        ("Permit applications", "The tracking page says 'received' and has said that since spring."),
        ("Housing services", "I only found out my application was stalled because I walked in and asked."),
        ("Public transportation", "I applied for a reduced fare card and nobody told me if it was approved or lost."),
        ("Utility services", "No reference number, no update, nothing. I do not know if my leak report exists."),
        ("Municipal administration", "Each time I call about my complaint, they cannot tell me its status."),
    ],
    "repeated_information": [
        ("Housing services", "I had to give my address and household details again at every desk."),
        ("Utility services", "I uploaded proof of identity online and then had to hand the same copy in at the office."),
        ("Permit applications", "Planning asked for the site drawings that the building office already had from me."),
        ("Municipal administration", "Three departments each made me fill in the same personal details form."),
        ("Public transportation", "To renew my senior pass I had to re-submit documents they have held for years."),
        ("Housing services", "After being transferred I had to explain my whole situation from the beginning."),
        ("Utility services", "Moving house meant entering identical information for water, waste and parking separately."),
    ],
    "office_hours_block": [
        ("Municipal administration", "The licence counter is only open weekday mornings, so I had to lose a shift to get there."),
        ("Permit applications", "Permit inspections can only be booked by phone between 9 and 11, when I am at work."),
        ("Housing services", "I used two days of unpaid leave because the housing office closes at 3pm."),
        ("Utility services", "You cannot set up a payment plan online and the desk shuts before I finish work."),
        ("Public information", "The information desk closes over lunch, which is the only time I can visit."),
        ("Municipal administration", "Nothing can be done in the evening or on Saturday, so working parents are stuck."),
    ],
    "online_form_failure": [
        ("Permit applications", "The online permit form timed out and deleted everything I had typed."),
        ("Housing services", "The upload button on the housing application does nothing on my phone."),
        ("Utility services", "The payment page crashed twice and I could not tell if I had been charged."),
        ("Permit applications", "The form rejects my file without saying why, so I gave up and went in person."),
        ("Public transportation", "The fare card website logs me out halfway through the application."),
        ("Housing services", "I abandoned the online application after the page froze on the third step."),
    ],
}
# Looks like one topic but the reports contradict each other and point to different causes.
CONTRADICTORY = [
    ("Public transportation", "Bus 14 is always late in the morning, at least fifteen minutes."),
    ("Public transportation", "Bus 14 has been punctual every day this month, I have no complaints."),
    ("Public transportation", "The 14 left early and I missed it by a minute."),
    ("Public transportation", "My late arrival was down to roadworks on the bridge, not the bus company."),
    ("Public transportation", "The arrivals board showed a bus that never came."),
]
# Real but too few reports to call recurring.
THIN = [
    ("Public information", "The recorded phone message is in English only and my mother could not follow it."),
    ("Housing services", "No interpreter was available when I asked about my tenancy in Spanish."),
]
ISOLATED = [
    ("Public transportation", "A bus shelter on Oak Road has a cracked bench."),
    ("Utility services", "A contractor left a pile of soil on the pavement after a pipe repair."),
    ("Municipal administration", "The car park ticket machine at the town hall swallowed a coin."),
    ("Public information", "The festival poster had the wrong start time."),
    ("Permit applications", "My approved permit was posted to my neighbour once."),
    ("Housing services", "The lift in the housing office was out of order on Tuesday."),
    ("Utility services", "Street light outside my house flickers at night."),
    ("Public transportation", "The driver was rude to a passenger with a stroller."),
    ("Municipal administration", "The library fine system charged me for a book I had returned."),
    ("Public information", "The city newsletter arrives twice."),
    ("Public transportation", "Lost property office never found my umbrella."),
    ("Utility services", "Recycling bin was not replaced after it broke."),
    ("Permit applications", "The inspector arrived earlier than expected and I was in the shower."),
    ("Municipal administration", "Parking restrictions near the school are poorly signed."),
    ("Public information", "The park map on the noticeboard is faded."),
    ("Housing services", "A repair worker forgot to close the garden gate."),
    ("Public transportation", "The seats on the number 3 tram are uncomfortable."),
    ("Utility services", "Water pressure dropped for one afternoon last week."),
    ("Municipal administration", "The council meeting stream had poor audio."),
    ("Public information", "I could not find the opening date of the new pool."),
]
POSITIVE = [
    ("Permit applications", "My permit was approved in nine days and the officer was very helpful."),
    ("Housing services", "The new booking system for housing advice worked well for me."),
    ("Utility services", "Opening my water account took ten minutes and was straightforward."),
    ("Public transportation", "The reduced fare card arrived quickly."),
    ("Public information", "The person at the information desk explained everything clearly."),
    ("Municipal administration", "Renewing my licence online was easy this year."),
]


def main() -> None:
    rows: list[dict] = []
    key: dict[str, list[str]] = {}

    def add(group: str, service: str, text: str, submitter: str) -> None:
        number = len(rows) + 1
        reference = f"SYN-{number:03d}"
        rows.append({
            "reference": reference,
            "submitter_id": submitter,
            "date": (date(2026, 1, 5) + timedelta(days=(number * 37) % 330)).isoformat(),
            "service": service,
            "text": text,
        })
        key.setdefault(group, []).append(reference)

    for index, (name, entries) in enumerate(PATTERNS.items()):
        for n, (service, text) in enumerate(entries):
            add(name, service, text, f"p{index}-{n}")
            if n < 3:  # other residents report the same thing in other words
                add(name, service, f"Same problem here. {text}", f"p{index}-x{n}")
    for n, (service, text) in enumerate(CONTRADICTORY):
        add("contradictory", service, text, f"contra-{n}")
    for n, (service, text) in enumerate(THIN):
        add("thin", service, text, f"thin-{n}")
    for n, (service, text) in enumerate(ISOLATED):
        add("isolated", service, text, f"iso-{n}")
    for n, (service, text) in enumerate(POSITIVE):
        add("positive", service, text, f"pos-{n}")

    # One frustrated person filing the same complaint repeatedly must not look like many people.
    service, text = "Public transportation", "The ticket machine at Central Station will not take cards."
    for _ in range(100 - len(rows)):
        add("one_person_repeating", service, text, "rep-0")
    assert len(rows) == 100, len(rows)

    with open(HERE / "synthetic-demo-experiences.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (HERE / "answer_key.json").write_text(json.dumps({
        "synthetic": True,
        "must_find": {name: key[name] for name in PATTERNS},
        "must_not_be_recurring": {
            name: key[name] for name in ("thin", "isolated", "one_person_repeating")
        },
        "other": {name: key[name] for name in ("contradictory", "positive")},
    }, indent=1) + "\n")


if __name__ == "__main__":
    main()
