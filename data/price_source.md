# Price source (draft)

Source: Google AI Mode (an AI-generated answer from a Google search), pasted as received. The figures are model estimates. Not verified against market data or against the pages it may be based on.

Sources the answer says it relied on (this is the model's own claim, not checked):

- Listing and market-index sites: Madlan, Yad2, Realta, Homeless.
- Official sources: the Central Bureau of Statistics (rent survey and monthly rent index), the Tax Authority real-estate database, the Government Authority for Urban Renewal, and the municipal arnona orders of Tel Aviv-Yafo, Givatayim and Ramat Gan.

The answer itself adds that the tables combine these sources into one market estimate, and that any real rental also depends on the apartment's condition, floor, orientation and contract terms. No listing content from these sites is copied into this project.

Use: only to make the synthetic listings plausible. These are not market data, and no result should be presented as one.

Currency: ILS per month.

Contents of this file:

1. Rent by neighborhood and number of rooms (the price table).
2. Arnona and vaad by neighborhood.
3. Effect of special parameters on price (the pricing coefficients, as written in the source).
4. Rules for the generator (approved by the author, 2026-12-07).

An earlier version of this file also held a street-level table, a four-group rent table and a rent-and-standard-deviation table. The table in section 1 replaces them. They remain in the git history.

---

## 1. Rent by neighborhood and number of rooms

Each cell is a range, with the average in parentheses. A dash means the source gives no figure. "היצע נדיר" (rare supply) means the source says there are almost no such apartments.

How the price per sqm was computed, as the source describes it: monthly rent divided by the net built area, without sun balconies or parking, while reflecting the premium they add. Its example: a 3-room apartment of about 75 sqm in old Nachalat Yitzhak (108 per sqm) comes to about 8,100-8,200 a month, and an identical one in Borochov, Givatayim (95 per sqm) comes to about 7,150.

### tel_aviv

| שכונה | רחובות נבחרים | ממוצע למ"ר (טווח) | 1–1.5 חדרים | 2–2.5 חדרים | 3–3.5 חדרים | 4–4.5 חדרים | 5+ חדרים |
|---|---|---|---|---|---|---|---|
| לב תל אביב | רוטשילד, אלנבי, המלך ג'ורג', בוגרשוב, דיזנגוף | 155 (130–185) | 5,200–7,200 (6,100) | 7,000–10,200 (8,400) | 9,800–16,000 (12,200) | 14,000–19,500 (16,200) | 18,000–26,000+ (21,000) |
| הצפון הישן | בן יהודה, פרישמן, שד' בן-גוריון, נורדאו, בזל, ירמיהו | 148 (125–175) | 4,800–6,900 (5,750) | 6,800–9,800 (8,100) | 9,200–15,200 (11,600) | 13,000–18,500 (15,400) | 16,500–24,000 (19,500) |
| הצפון החדש | אבן גבירול, ז'בוטינסקי, פנקס, ויצמן | 138 (115–165) | 4,600–6,500 (5,450) | 6,500–9,200 (7,700) | 8,800–14,200 (10,900) | 12,200–17,200 (14,300) | 15,500–22,500 (18,500) |
| נווה צדק | שבזי | 175 (145–210) | 5,800–8,000 (6,800) | 7,800–11,500 (9,400) | 11,000–18,000 (14,000) | 15,500–23,000 (18,800) | 21,000–32,000+ (25,500) |
| כרם התימנים | הכרמל, נחלת בנימין | 135 (115–160) | 4,500–6,300 (5,300) | 6,200–8,600 (7,300) | 8,400–12,500 (10,100) | 11,200–15,500 (13,000) | היצע נדיר |
| פלורנטין | פלורנטין, ויטל, הרצל, לוינסקי | 125 (105–145) | 4,200–6,000 (5,000) | 5,500–8,000 (6,650) | 7,500–11,500 (9,100) | 10,000–13,500 (11,500) | היצע נדיר |
| יד אליהו | יגאל אלון, לה גוארדיה, דרך השלום | 98 (82–115) | 3,600–5,000 (4,250) | 4,900–6,700 (5,700) | 6,400–9,200 (7,600) | 8,400–11,200 (9,600) | 10,800–14,000 (12,200) |
| נחלת יצחק (ותיק) | עליית הנוער, עמק הברכה | 108 (90–125) | 4,000–5,500 (4,650) | 5,300–7,300 (6,250) | 7,000–10,200 (8,200) | 9,200–12,000 (10,500) | 12,000–15,500 (13,500) |
| נחלת יצחק (מגדלים) | תוצרת הארץ, יוסף זימן, נחלת יצחק | 122 (108–138) | — | 6,200–7,600 (6,900) | 8,200–11,200 (9,500) | 10,500–14,000 (12,200) | 13,500–17,500 (15,200) |
| רמת החייל | הברזל, ראול ולנברג | 118 (100–135) | 4,100–5,600 (4,800) | 5,600–7,600 (6,500) | 7,800–11,200 (9,300) | 10,200–13,800 (11,800) | 13,000–17,000 (14,800) |
| בבלי | הזוהר, יהודה המכבי | 150 (125–180) | 4,900–6,800 (5,800) | 6,900–9,600 (8,100) | 9,500–15,000 (11,800) | 13,200–19,000 (15,800) | 17,000–25,000+ (20,500) |
| רמת אביב | איינשטיין, חיים לבנון, ברודצקי | 120 (102–140) | 4,200–5,800 (4,950) | 5,800–8,200 (6,900) | 8,000–11,800 (9,600) | 10,500–14,500 (12,300) | 13,500–18,000 (15,500) |
| יפו | שדרות ירושלים, יפת | 110 (90–135) | 3,800–5,300 (4,500) | 5,000–7,400 (6,100) | 6,800–10,500 (8,300) | 9,000–13,200 (10,800) | 11,800–16,500 (13,800) |

### givatayim

| שכונה | רחובות נבחרים | ממוצע למ"ר (טווח) | 1–1.5 חדרים | 2–2.5 חדרים | 3–3.5 חדרים | 4–4.5 חדרים | 5+ חדרים |
|---|---|---|---|---|---|---|---|
| בורוכוב | בורוכוב, כצנלסון | 95 (82–112) | 2,950–4,400 (3,600) | 4,800–6,400 (5,550) | 6,100–8,400 (7,150) | 7,900–10,200 (8,800) | 9,800–13,200 (11,200) |
| שינקין | שינקין, ויצמן | 92 (80–108) | 2,900–4,300 (3,500) | 4,700–6,200 (5,400) | 6,000–8,000 (6,900) | 7,500–9,400 (8,350) | 9,200–12,000 (10,400) |
| ארלוזורוב | ארלוזורוב, גולומב | 90 (78–105) | 2,850–4,200 (3,450) | 4,600–6,100 (5,300) | 5,900–7,900 (6,800) | 7,600–9,500 (8,450) | 9,300–12,200 (10,600) |
| רמב"ם | רמב"ם, המעלות | 89 (77–104) | 2,850–4,150 (3,400) | 4,550–6,000 (5,250) | 5,850–7,700 (6,700) | 7,400–9,200 (8,200) | 9,100–11,800 (10,300) |
| קריית יוסף | סירקין, הל"ה, פועלי הרכבת | 84 (72–98) | 2,700–3,900 (3,250) | 4,300–5,700 (4,950) | 5,500–7,300 (6,300) | 7,000–8,800 (7,800) | 8,600–11,200 (9,800) |
| ההסתדרות | ההסתדרות, טבנקין, דרך יצחק רבין | 88 (76–105) | 2,800–4,100 (3,400) | 4,500–5,900 (5,150) | 5,700–7,800 (6,650) | 7,400–9,400 (8,300) | 9,200–12,400 (10,700) |

### ramat_gan

| שכונה | רחובות נבחרים | ממוצע למ"ר (טווח) | 1–1.5 חדרים | 2–2.5 חדרים | 3–3.5 חדרים | 4–4.5 חדרים | 5+ חדרים |
|---|---|---|---|---|---|---|---|
| מתחם הבורסה | אבא הלל, תובל, היצירה, ז'בוטינסקי | 102 (88–120) | 3,500–4,900 (4,150) | 5,200–7,100 (6,100) | 6,800–9,300 (7,900) | 8,600–11,000 (9,700) | 10,800–14,500 (12,400) |
| לב העיר | ביאליק, הרצל, קריניצי, ארלוזורוב | 85 (72–100) | 2,900–4,200 (3,500) | 4,400–5,800 (5,050) | 5,600–7,500 (6,450) | 7,100–8,600 (7,800) | 8,800–11,200 (9,900) |
| נחלת גנים | רוקח, הפודים | 88 (75–102) | 2,950–4,250 (3,550) | 4,600–6,000 (5,250) | 5,900–7,700 (6,700) | 7,400–9,100 (8,200) | 9,200–11,800 (10,400) |
| תל יהודה | הרא"ה, חיבת ציון | 86 (74–100) | 2,850–4,100 (3,400) | 4,500–5,900 (5,150) | 5,800–7,600 (6,600) | 7,200–8,800 (7,950) | 9,000–11,500 (10,100) |
| נגבה | נגבה, עוזיאל | 82 (70–95) | 2,750–3,950 (3,300) | 4,300–5,600 (4,900) | 5,500–7,200 (6,250) | 6,800–8,400 (7,550) | 8,500–10,800 (9,500) |
| מרום נווה | חזון איש, תרצה | 92 (80–106) | — | 4,900–6,400 (5,600) | 6,700–8,600 (7,550) | 8,300–10,000 (9,100) | 10,000–12,600 (11,200) |
| רמת חן | אלוף שדה, רזיאל, דרך הטייסים | 95 (82–110) | — | 5,000–6,600 (5,750) | 6,900–9,000 (7,850) | 8,600–10,800 (9,600) | 10,500–13,500 (11,900) |
| רמת עמידר | דרך בן-גוריון, הירדן | 76 (65–88) | 2,600–3,700 (3,100) | 4,000–5,200 (4,550) | 5,100–6,600 (5,800) | 6,300–7,800 (7,000) | 7,900–10,000 (8,900) |
| קריית קריניצי | דרך שיבא, אהרון קציר | 94 (82–108) | — | 5,000–6,500 (5,700) | 6,800–8,800 (7,700) | 8,500–10,600 (9,450) | 10,400–13,200 (11,700) |

---

## 2. Arnona and vaad by neighborhood

Monthly estimates, from the same source. Rent is in section 1. The source also gave a "total monthly cost" estimate; it is not kept, because the total is computed in code (`costs.py`).

Note from the source about Givatayim: arnona is fairly uniform, and the main variance comes from buildings that went through TAMA 38 (with mamad, elevator and parking) compared with old public-housing blocks.

| עיר | שכונה | ארנונה חודשית מוערכת | ועד בית / ניהול חודשי |
|---|---|---|---|
| tel_aviv | לב תל אביב | 650 – 950 | 500 – 2,500 |
| tel_aviv | הצפון הישן | 600 – 900 | 400 – 1,800 |
| tel_aviv | הצפון החדש | 550 – 850 | 450 – 1,800 |
| tel_aviv | נווה צדק | 680 – 980 | 600 – 3,500 |
| tel_aviv | כרם התימנים | 600 – 880 | 300 – 1,100 |
| tel_aviv | פלורנטין | 450 – 700 | 250 – 950 |
| tel_aviv | יד אליהו | 380 – 580 | 250 – 900 |
| tel_aviv | נחלת יצחק | 420 – 640 | 400 – 1,500 |
| tel_aviv | רמת החייל | 480 – 720 | 500 – 1,900 |
| tel_aviv | בבלי | 680 – 980 | 1,500 – 4,500 |
| tel_aviv | רמת אביב | 500 – 780 | 400 – 1,600 |
| tel_aviv | יפו | 400 – 650 | 300 – 1,500 |
| givatayim | בורוכוב | 420 – 690 | 200 – 750 |
| givatayim | שינקין | 410 – 680 | 180 – 700 |
| givatayim | ארלוזורוב | 400 – 660 | 200 – 800 |
| givatayim | רמב"ם | 400 – 650 | 180 – 650 |
| givatayim | קריית יוסף | 380 – 600 | 150 – 500 |
| givatayim | ההסתדרות | 410 – 680 | 250 – 1,100 |
| ramat_gan | לב העיר | 550 – 850 | 200 – 900 |
| ramat_gan | מתחם הבורסה | 650 – 950 | 800 – 1,800+ |
| ramat_gan | נחלת גנים | 500 – 780 | 250 – 750 |
| ramat_gan | תל יהודה | 480 – 720 | 200 – 550 |
| ramat_gan | נגבה | 450 – 680 | 180 – 500 |
| ramat_gan | מרום נווה | 550 – 820 | 400 – 1,100 |
| ramat_gan | רמת חן | 600 – 900 | 300 – 900 |
| ramat_gan | רמת עמידר | 400 – 600 | 150 – 450 |
| ramat_gan | קריית קריניצי | 550 – 850 | 500 – 1,400 |

---

## 3. Effect of special parameters on price (pricing coefficients)

As written in the source, for two apartments on the same street and of the same size:

- ממ"ד דירתי (+12% עד +20%): the most significant parameter in the market. In Nachalat Yitzhak, Givatayim and Ramat Gan, a 3-room apartment with a mamad usually rents for about 1,000 to 1,800 more than an identical one without.
- פינוי-בינוי / תמ"א 38 בתהליך (-15% עד -30%):
  - Pre-demolition (pinui-binui): apartments slated for demolition within 6-18 months (common in Kiryat Yosef in Givatayim, Ramat Amidar and Tel Yehuda in Ramat Gan, and parts of Nachalat Yitzhak) are offered at a 20%-30% discount, with an eviction clause of 60-90 days.
  - A building under TAMA 38/1 (strengthening while occupied): a discount of 15%-25% because of scaffolding, dust and daytime construction noise.
- מגדל חדש עם חברת ניהול (+15% עד +25% בשכירות + עלות שוטפת): on top of the rent, management fees of 900-1,800 per month (versus 150-300 in a regular building).
- חניה פרטית (+700 עד +1,300 לחודש): in Tel Aviv (including Nachalat Yitzhak) and in Borochov/Shinkin in Givatayim, private parking is a fixed addition to the rent.
- קומה 3–4 ללא מעלית (-10% עד -18%): in old buildings without an elevator (mainly the Old North, old Nachalat Yitzhak and central Ramat Gan/Givatayim), each floor above the second lowers the closing price significantly.

---

## 4. Rules for the generator (approved by the author, 2026-12-07)

These are our own decisions, not part of the source. Each line says where its number comes from.

| Item | Value | Where it comes from |
|---|---|---|
| mamad | +16% | Middle of the source range (+12% to +20%) |
| mamak (floor-level protected space) | +8% | Assumption: half of the mamad |
| shared building shelter | +4% | Assumption: a quarter of the mamad |
| no elevator, floor 3-4 | -14% | Middle of the source range (-10% to -18%) |

| Item | Value | Where it comes from |
|---|---|---|
| price rounding, ILS | 50 | Author decision (2026-12-07): a price like 7,343 does not look like a real listing |

Price row by street (decided 2026-12-07). A street listed here is priced by this row of section 1; any other street is priced by the row named after its neighborhood. A street in a neighborhood with no row of its own, and not listed here, is an error. The city is part of the key, because the same street name exists in more than one city.

| City | Street | Price row |
|---|---|---|
| tel_aviv | עליית הנוער | נחלת יצחק (ותיק) |
| tel_aviv | תוצרת הארץ | נחלת יצחק (מגדלים) |

Further rules:

- Only the highest protection tier counts: an apartment with a mamad in a building with a shelter gets +16%, not both.
- Not used in V1: private parking (already a separate cost in `FieldCosts`), pinui-binui and TAMA 38, and new tower with a management company (the schema has no building-type field).
- Rent: drawn from the range of the neighborhood and the room group in section 1. Noise: the range is about the average plus or minus 2 standard deviations, so sigma is a quarter of the range, and the generated price is clipped to the range. No separate standard deviation is requested from the source.
- Order (decided 2026-12-07): draw, then clip to the range, then apply the coefficients, then round. Coefficients applied before clipping would be erased at the top of the range. So a final price may fall outside the source range, on purpose.
- The coefficients are computed from the apartment's true facts, not from what is written in the listing's fields.
- Combining coefficients (decided 2026-12-07; the source does not say): they are multiplied, not added. A mamad and no elevator on floor 3 give 1.16 × 0.86. Each coefficient is a relative effect on the price of an otherwise identical apartment.
- Rounding (decided 2026-12-07): to the nearest multiple of the rounding value; a price exactly halfway goes up (7,325 becomes 7,350).
- No elevator on floor 5 or higher: not produced (decided 2026-12-07). The source gives a number only for floors 3-4.
- A dash or "rare supply" in section 1 means the generator does not produce that combination of neighborhood and room group.

Notes on how this file fits the rest of the project:

- Section 1 replaces the rent columns of the earlier tables (the neighborhood table, the street table and the four-group table). What stays from the earlier file is arnona and vaad (section 2, because the new table does not include them), the coefficients (section 3) and the rules (this section).
- Nachalat Yitzhak appears as two rows, old and towers, while `data/locations.json` has one neighborhood with two streets. Decided (2026-12-07): the row is chosen by street, עליית הנוער to "נחלת יצחק (ותיק)" and תוצרת הארץ to "נחלת יצחק (מגדלים)", as listed in the "price row by street" table above. Both streets of the neighborhood in `data/locations.json` are listed. So no 1-room listing is produced on תוצרת הארץ. Section 1 also lists streets that are not in `data/locations.json` (עמק הברכה, יוסף זימן, נחלת יצחק).
- Shinkin in Givatayim: in `data/locations.json` the street שינקין belongs to Borochov (by the "first row" rule), while section 1 has a separate Shinkin row that includes that street. Decided (2026-12-07): kept as it is. The price follows the neighborhood in `data/locations.json`, so the street שינקין is priced by the Borochov row. The location file is not changed for the price file; neither is verified.
- Dashes and "rare supply": there are no studio listings in רמת חן, מרום נווה, קריית קריניצי and Nachalat Yitzhak (towers), and no 5+ room listings in כרם התימנים and פלורנטין. The generator does not produce them.
- Area and price: the source gives a price per sqm, which would allow tying `area_sqm` to the price. It gives only one example (about 75 sqm for 3 rooms), so this is not part of the first version.