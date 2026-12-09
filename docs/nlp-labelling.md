# Labelling guide

How to label crisis messages for the NLP eval (gameplan Phase 4). For each message you write down
what a careful human dispatcher would understand from it. You judge the message itself, never what
you think the system will output.

The file is a spreadsheet saved as CSV (`backend/eval/data/`). One row is one message. Open it in
Numbers, Excel or Google Sheets. Save it back as CSV (in Excel: "CSV UTF-8"). Don't rename,
reorder, add or delete columns.

## The columns

| Column | What to write |
|---|---|
| `id` | Already filled. Leave it alone. New rows: the next number, like `dev-102`. |
| `text` | The message, exactly as someone would send it. Typos and all. Use a fake phone number like 9876543210, never a real one. |
| `source` | Who wrote the message: `claude-draft`, `krish`, `friend-1`, `friend-2` … (one number per friend), or `correction` (a reporter's correction in the app; **not used until real reporters exist**, Phase 8: today's corrections are test-run data). |
| `tags` | What makes the message hard. Several are fine, separated by commas. See [Tags](#tags). |
| `is_request` | `yes` if someone is asking for help, `no` if not. See [Is it a request?](#is-it-a-request) |
| `need_type` | The main need. One of the eight [need types](#need-types). Blank when `is_request` is `no`. |
| `other_needs` | Any other needs in the message, separated by commas. Usually blank. |
| `quantity` | How many **units** of the main need are asked for. A number, or blank. See [Quantity](#quantity-and-affected-count). |
| `affected_count` | How many **people** are affected. A number, or blank. |
| `location` | Where help is needed. See [Location](#location). Never blank: write `none` if there is no place. |
| `urgency` | `U1` to `U5`. See the [rubric](#urgency-u1-to-u5). **Krish labels this column.** |
| `notes` | Anything you were unsure about, in a few words. Optional. |

When you're done, run the checker (or ask Claude to run it). It tells you, row by row, what to fix:

```bash
make eval-check FILE=backend/eval/data/dev_candidates.csv
```

## Need types

| Need type | Means | Examples |
|---|---|---|
| `rescue` | Someone is trapped, in immediate physical danger, or missing, and has to be found or got out: collapse, fire, rising water, stuck lift, live wire. **Fire and missing people always count as rescue.** | "3 people trapped in the lift", "aag lagi hai", "can't reach my brother since the flood" |
| `medical` | Injury, illness or medical supplies: ambulance, doctor, medicine, oxygen, wheelchairs. | "need an ambulance", "insulin finished", "baby has high fever" |
| `water` | Drinking water: bottles, tanker. | "paani khatam", "water tanker needed" |
| `food` | Meals, rations, milk, baby food. | "50 food packets", "khana chahiye" |
| `shelter` | A place to stay, tents, tarpaulins, a roof. | "15 families need somewhere to sleep", "need tents" |
| `blankets` | Blankets, dry or warm clothes. | "30 kambal chahiye", "dry clothes for the kids" |
| `transport` | A vehicle to move people or things when nobody is trapped. | "need a tempo to shift 25 people to the camp" |
| `other` | A real request that fits none of the above: sandbags, sanitary pads, a fallen electric pole, or a request that doesn't say what is needed. | "need sandbags", "help please" |

**Several needs in one message.** `need_type` is the one that comes first in this order:

> rescue › medical › water › food › shelter › blankets › transport › other

Put the rest in `other_needs`. Only count a need the message asks for or clearly implies.

- "Need 10 tents and 40 blankets" → `need_type` shelter, `other_needs` blankets.
- "Need ambulance and rescue team, wall fell on the kids" → rescue, other_needs medical.
- "Food, water and medicines for 60 people" → medical, other_needs `water, food`.

## Quantity and affected count

- **`quantity`** is the number of **units to send** for the main need: ambulances, food packets,
  blankets, tankers, boats. "a" or "an" counts as 1 ("need an ambulance" → 1).
- **`affected_count`** is the number of **people** affected.
- **Per-person needs (food, water, blankets):** when the message gives only a head-count and no
  units, quantity equals the head-count. "Food for 20 people" → quantity 20, affected count 20.
- **Every other need:** a head-count is not a quantity. "5 people injured, send help" → quantity
  blank, affected count 5. "8 of us on the roof" → quantity blank, affected count 8.
- If the message gives units, use them, even for a per-person need: "a water tanker for 200
  people" → quantity 1, affected count 200.
- Vague words ("some", "lots of", "a few", "several") → leave it blank and add the tag
  `vague-quantity`.
- Families or households instead of people → leave `affected_count` blank and write
  "N families" in notes.
- Several needs → `quantity` is for the main need only.

| Message | quantity | affected_count |
|---|---|---|
| "Need 2 ambulances, a bus hit three people" | 2 | 3 |
| "Kurla West mein 20 logon ko khana chahiye" (food, per person) | 20 | 20 |
| "Blankets for around 25 kids" (blankets, per person) | 25 | 25 |
| "We are 8 people stuck on the roof" (rescue, not per person) | blank | 8 |
| "Medicines for 30 kids with fever" (medical, not per person) | blank | 30 |
| "Water tanker needed, 200 people without water" (units given) | 1 | 200 |
| "Need some blankets, patients waiting in the rain" | blank | blank |
| "Need 10 tents and 40 blankets" | 10 | blank |
| "40 families need water" | blank | blank (notes: 40 families) |

## Location

Write **where help is needed**. For transport, that's the pickup point, not the destination.

1. **A place on the list below** (or clearly the same place: "Dadar stn", "Andheri station ke
   paas", "sion hospital gate"): write the list name exactly, e.g. `Dadar Station`. A street
   inside a listed area counts as that area ("Juhu Tara Road" → `Juhu`).
2. **An area the list only has in parts** ("Kurla", "Andheri", with no East/West/station): write
   it as the message says it, `Kurla`.
3. **A place not on the list:** write it short, as the message says it: `Chembur`,
   `Worli Koliwada`, `Mankhurd station`.
4. **No place, or only "Mumbai":** write `none`, and add the tag `no-location`.
5. **Several places:** the one where help is needed. If you can't tell, the first one.

**The list** (the app's built-in place list, `MUMBAI_LANDMARKS` in
`backend/app/services/location.py`):

- Stations: Andheri Station, Bandra Station, Borivali Station, Churchgate Station, Dadar Station,
  Ghatkopar Station, Goregaon Station, Jogeshwari Station, Kurla Station, Malad Station,
  Mulund Station, Mumbai Central, Santacruz Station, Thane Station, Vikhroli Station,
  Vile Parle Station
- Areas: Andheri East, Andheri West, Bandra East, Bandra West, Colaba, Dadar East, Dadar West,
  Dharavi, Ghatkopar East, Ghatkopar West, Juhu, Kurla East, Kurla West, Malad East, Malad West,
  Powai, Santacruz East, Santacruz West, Versova
- Hospitals: Cooper Hospital, Govindi Hospital, KEM Hospital, Lilavati Hospital, Nair Hospital,
  Rajawadi Hospital, Sion Hospital
- Landmarks: Gateway of India, Haji Ali, Juhu Beach, Mahalaxmi Temple, Marine Drive, Powai Lake,
  Siddhivinayak Temple

(The list also has "Ghatkoppar", a misspelling kept for matching. Always write `Ghatkopar Station`.)

## Is it a request?

`yes` when someone asks for help or supplies for people in need, even if they don't say "please"
or "need" ("water is rising and the kids are scared" is a request).

`no` for everything else. Then leave `need_type`, `other_needs` and `quantity` blank, still fill
`location` (or `none`), and the urgency is always **U5**. Add the tag `non-request`.

- chat or forwarded news: "Kal school khule rahenge?", "Forwarded: BMC says stay indoors after 6 pm"
- information questions: "Is the Eastern Express Highway open?", "Where can I donate clothes?"
- thanks, and offers to give help: "We can lend our tempo for the relief work"

## Urgency (U1 to U5)

Ask one question: **what happens if nobody comes for a while?** Judge what is at stake, not the
tone. Calm words about a dangerous situation are still dangerous. "URGENT!!!" about a small need
doesn't make it urgent.

| Level | What's at stake | Examples |
|---|---|---|
| **U1** Critical | **A life, now.** Someone may die or be harmed for life within the hour: not breathing or not waking, heavy bleeding, trapped in fire, collapse or rising water, electric shock, stroke signs. | "Bus overturned near Sion Circle, people stuck under it" · "My father isn't waking up" (said calmly, still U1) · "Not bleeding, but he fell off the ladder and can't feel his legs" ("not bleeding" doesn't lower it: the rest is serious) |
| **U2** Urgent | **Serious harm within hours.** Nobody is dying this minute, but things get badly worse today without help: essential medicine run out, a high fever in a child, water still rising around people who can't move, a broken bone. | "My son has had a high fever since last night and keeps vomiting" · "Papa ki BP ki dawai khatam ho gayi, aaj raat tak chahiye" · "A stray dog bit my daughter's leg, it's bleeding a little and swelling" |
| **U3** Needs help today | **Real hardship, no danger in the next few hours.** Hunger, no drinking water for a day, no shelter tonight, cold, a minor injury. | "Nobody is hurt, but the stove got washed away and we can't cook" ("nobody is hurt" lowers it) · "We need tarpaulins, the roof leaks and the kids sleep wet" · "Bachchon ke liye doodh chahiye, dukaan band hai" |
| **U4** Can wait | **Help wanted, but it can wait more than a day**, or the sender says it isn't urgent and nothing in the message says otherwise. | "Not urgent: please send buckets and phenyl for cleaning next week" · "Can someone fix the broken tap at the relief camp?" · "Need school books for the kids at the shelter" |
| **U5** No action | **Not a request**, or nothing needs doing: chat, questions, thanks, offers. | "Is the Sion flyover open?" · "Thanks to everyone who helped in Chembur" · "Can I volunteer at the Dadar camp this weekend?" |

**Understatement.** People in shock often play things down: "small issue", "we'll manage", "she's
just very sleepy", "thodi takleef". Label the situation they describe, not their words. Someone
who won't wake up is U1 however politely it's said.

**Negation.** "Not bleeding", "no one is hurt", "nobody trapped", "koi zakhmi nahi" take away only
the thing they deny. Label what is left.

**When you're unsure:** pick the level you think is closer and write a short note (e.g. "U2 or
U3: depends how old the baby is"). If it's exactly in between, pick the more urgent one: a missed
emergency costs more than an extra visit.

## Tags

Add every tag that applies, separated by commas.

| Tag | When |
|---|---|
| `english` | Written in English. |
| `hinglish` | Hindi words in Roman script, alone or mixed with English. |
| `typos` | Misspellings or SMS shorthand ("ambulence", "pls hlp", "ppl"). |
| `multi-need` | More than one need (`other_needs` isn't blank). |
| `vague-quantity` | An amount without a number ("some", "lots of", "a few"). |
| `no-location` | `location` is `none`. |
| `negation` | Says what is *not* happening ("not bleeding", "nobody trapped"). |
| `non-request` | `is_request` is `no`. |
| `understatement` | Plays down something serious. |
