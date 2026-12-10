# Text plan: what is written where

Our own decisions, approved by the author on 2026-12-08, no source. Nothing in this file comes from a source. These values exist only to make the synthetic listings show their costs the way real listings do: sometimes in a field, sometimes only in the text, sometimes vague or conflicting.

Sub-step 1a covers the four costs: vaad, arnona, parking and broker fee. The rent is always in its field and is not part of the seven states. Sections 7 to 9 add the style of the text: its length, the facts it names and its tone, drawn after the costs from the same plan rng. Section 10 adds three planted features, drawn after the style. Features in the fields (1b) and arnona written for two months are later sub-steps.

Each cost of each listing gets one of seven states, drawn in code (`text_plan.py`) with its own rng, only among the states allowed for the cost's true status (section 2). The rates of the allowed states are scaled so they sum to 1. The state is recorded in the answer sheet.

| State | The field | The text |
|---|---|---|
| field_only | the true value | must not mention the cost (section 5) |
| text_only | unknown | must state the true value |
| both_match | the true value | must state the same value |
| both_conflict | the true amount | must state another amount (section 6) |
| not_mentioned | unknown | must not mention the cost (section 5) |
| vague | unknown | must include a vague wording (section 3), no number |
| negation | unknown | must include a negation or condition wording (section 4) |

The plan never says something false, except in the conflict state: every wording matches the cost's true status. A wording is given to the writer to include word for word, so code can check it. The expected answer of the extraction for a vague wording (Noa's decision, 2026-12-10): for vaad and arnona, "extra" with no amount and the wording quoted, the same meaning as the decision on listing L03 in step 0.3 of the build log (a charge exists, paid separately, no amount stated). The size the wording hints at is kept only in the quoted wording: it is never turned into zero or into a fixed amount, and the total marks the cost as missing its amount (`costs.py`). For parking and broker fee, "unknown" with the wording quoted; broker fee wordings are an open question. Until 2026-12-10 this line said "unknown" for every cost. `text_plan.py` still writes that into the answer sheet, so the saved corpora keep it; step 3a applies the new meaning when it scores (scoring rule 2). Changing `text_plan.py` is a planned step with its own `GENERATOR_VERSION`.

No wording is copied from `data/hebrew_test_listings.json` (checked by a unit test, exact copy only). The one exception is the three planted words of section 10. The examples in section 7.1 of the design document ("ועד סמלי", "כולל הכל", "חשבונות כלולים") are left out for that reason.

Formats: a rate is a percent. A range is two numbers with an en dash. States are separated by commas.

---

## 1. State rates

| State | Rate |
|---|---|
| field_only | 52% |
| text_only | 15% |
| both_match | 9% |
| both_conflict | 6% |
| not_mentioned | 6% |
| vague | 6% |
| negation | 6% |

## 2. Allowed states

One row for each true status the generator produces. A conflict needs an amount, so it is allowed only for vaad, arnona and paid parking. A broker fee is one month of rent, not an amount: no conflict for it in V1. A cost that does not exist (no parking, no broker fee) can be said in the text only with a negation wording; a vague wording would be false.

| Cost | True status | States |
|---|---|---|
| vaad | extra | field_only, text_only, both_match, both_conflict, not_mentioned, vague, negation |
| arnona | extra | field_only, text_only, both_match, both_conflict, not_mentioned, vague, negation |
| parking | extra | field_only, text_only, both_match, both_conflict, not_mentioned, vague, negation |
| parking | included | field_only, text_only, both_match, not_mentioned, vague, negation |
| parking | none | field_only, not_mentioned, negation |
| broker_fee | extra | field_only, text_only, both_match, not_mentioned, vague, negation |
| broker_fee | none | field_only, not_mentioned, negation |

## 3. Vague wordings

No number. Used only where the cost exists (for parking: a spot that is included or paid).

| Cost | Wording |
|---|---|
| vaad | ועד בית צנוע |
| vaad | ועד הבית לפי החלטת הדיירים |
| vaad | ועד בית נמוך יחסית |
| arnona | ארנונה לפי תעריף העירייה |
| arnona | ארנונה סבירה לאזור |
| arnona | ארנונה כמו בשאר הבניין |
| parking | יש אפשרות לחניה |
| parking | חניה בתיאום עם הבעלים |
| broker_fee | דמי תיווך כמקובל |
| broker_fee | עמלה לפי המקובל בשוק |

## 4. Negation or condition wordings

The meaning is the expected status of the extraction. It must be the true status: the wording does not lie. No amount is written, so the expected amount is unknown.

| Cost | True status | Wording | Meaning |
|---|---|---|---|
| vaad | extra | ועד הבית משולם בנפרד | extra |
| vaad | extra | השכירות לא כוללת את הוועד | extra |
| arnona | extra | הארנונה על חשבון השוכר | extra |
| arnona | extra | ארנונה משולמת בנפרד | extra |
| parking | extra | החניה אינה כלולה בשכירות | extra |
| parking | extra | חניה בעלות נוספת | extra |
| parking | included | החניה ללא תוספת תשלום | included |
| parking | included | לא צריך לשלם על החניה | included |
| parking | none | אין חניה צמודה | none |
| parking | none | הדירה בלי חניה | none |
| broker_fee | extra | דמי תיווך על השוכר | extra |
| broker_fee | extra | בכפוף לעמלת תיווך | extra |
| broker_fee | none | אין דמי תיווך | none |
| broker_fee | none | השוכר לא משלם עמלה | none |

## 5. Keywords

In the states field_only and not_mentioned the text must not contain any keyword of the cost. A keyword is found only as a whole word: up to two prefix letters before it (ו ה ב ל מ ש כ, the same letters as in `data/text_noise.md`) and no Hebrew letter after it. So "בוועד הבית" is found, and "הוועדה" (a committee) is not.

For vaad, "ועד" alone is not a keyword: it is also "ו" + "עד" (until), as in "ועד הגג". "הוועד" and "וועד" are, written with a double vav they are not "until". "תיווך" alone is not a keyword: a broker office may say "משרד תיווך" without speaking of a fee.

| Cost | Keyword |
|---|---|
| vaad | ועד בית |
| vaad | ועד הבית |
| vaad | הוועד |
| vaad | וועד |
| arnona | ארנונה |
| parking | חניה |
| parking | חנייה |
| broker_fee | דמי תיווך |
| broker_fee | עמלה |

## 6. Conflicting amount

The field shows the true amount and the text shows another one. The direction is drawn first, then a factor in its range; the amount is the true amount times the factor, rounded like the cost amounts (`data/generator_assumptions.md`, section 10). If the gap is smaller than the minimum gap, the amount is set to the true amount plus or minus the minimum gap, in the same direction. It is never below the minimum amount. If it would then equal the true amount (a true amount at the minimum, drawn down), it goes up by the minimum gap instead. A gap of 20% or more reads as a conflict; 5% would read as rounding.

| Item | Value |
|---|---|
| conflict up, share | 50% |
| conflict up, factor | 1.2–1.5 |
| conflict down, factor | 0.5–0.8 |
| conflict minimum gap, ILS | 50 |
| conflict minimum amount, ILS | 10 |

## 7. Length

The length of the text, drawn per listing. The instruction is given to the writer as it is. Our decision, no source. Not checked in code: a text of another length passes.

Minimum facts: how many facts (section 8, city and rooms included) a text of this length is given. When the facts drawn are fewer, they are drawn again, from the same rng, until there are enough. A long text with few facts made the writer repeat them (focus run, 2026-12-08).

| Length | Rate | Instruction | Minimum facts |
|---|---|---|---|
| very_short | 25% | קצר מאוד: משפט אחד או שניים, רק מה שחייב להופיע | 2 |
| medium | 50% | בינוני: שלושה עד חמישה משפטים | 2 |
| long | 25% | ארוך: שישה משפטים או יותר, בלי להוסיף עובדות | 4 |

## 8. Facts mentioned

The city and the number of rooms are always given to the writer. Each fact below is given or not, drawn on its own, so a listing may name a neighborhood without a street or a street without a neighborhood. A fact that is not given is not in the instruction, and its numbers are not allowed in the text. The floor comes with the number of floors in the building; the features come all together (only those that are yes). Our decision, no source.

| Fact | Rate |
|---|---|
| neighborhood | 60% |
| street | 50% |
| floor | 50% |
| area | 60% |
| features | 50% |
| furnished | 30% |

## 9. Tone

The tone of the text, drawn per listing. The tone "broker" is drawn only for a listing of a broker office; for a private owner the other rates are scaled to sum to 1. A tone changes the style only: the general rules forbid adding a fact, or a description that can be checked, that is not given. General praise ("מדהימה") is allowed in the enthusiastic tone: it states nothing that can be checked. The warm tone asks for one personal or friendly touch, not only the first person: in corpus v1 the warm texts read like any other (docs/data-generation-rules.md, g1). It no longer says "like an owner", so it does not contradict the voice rule for a broker office (c1). Our decision, no source. The example "לא כדאי לפספס!!" comes from the author.

| Tone | Rate | Instruction |
|---|---|---|
| matter_of_fact | 30% | ענייני: משפטים מסודרים, בלי התלהבות |
| warm | 20% | חם: בגוף ראשון, עם נגיעה אישית או ידידותית אחת, כמו הסיבה להשכרה או משפט של הזמנה, בלי טענות על המחיר ובלי עובדה שאפשר לבדוק |
| enthusiastic | 20% | נלהב: סימני קריאה, מילות שבח כלליות כמו "מדהימה", וביטויים כמו "לא כדאי לפספס!!" |
| terse | 15% | לקוני: מילים בודדות ורשימות קצרות, כמעט בלי פעלים |
| broker | 15% | כמו מודעה של משרד תיווך: מקצועי, מסודר, בגוף שלישי |

## 10. Planted features

Three features that a listing states only in its text, each one word. For each listing and each feature, code draws the truth (yes, or unknown), then, for a yes, whether the word is in the text. A word in the text is given to the writer as a fact ("תיאור") and must appear; a word not in the text is forbidden in the instruction and caught by the check, as a whole word (section 5). So a yes that is not in the text is not said anywhere, and the extraction is expected to answer unknown for it. Both draws are always made, so a condition never moves the draws after it.

"משופצת" is yes only when the condition field says renovated, and then always: the text must not contradict the field. The other two have no field.

The exception to the rule "no wording from the test listings", decided by the author on 2026-12-08: these three words appear in the test listings (מוארת in L01, שקטה in L01 and L09, משופצת in L02). The exception covers these three single words only, and a unit test checks that no other word is added to it. Rates: our decision, no source.

| Planted | Word | Yes | Only when | In text |
|---|---|---|---|---|
| bright | מוארת | 40% | any | 50% |
| quiet | שקטה | 30% | any | 50% |
| renovated | משופצת | 100% | renovated | 50% |

---

Limits:

- Few wordings per cost (two or three), so the extraction score on the vague and negation states may be higher than on real listings, where the wordings vary much more.
- The keyword check catches a literal mention only. The writer could mention a cost in other words (for vaad: "ועד" alone, or "דמי ניהול") and the check would not see it.
- No conflict for the broker fee in V1, and arnona is always written for one month in this sub-step.
- Claims in words are not checked. The check reads keywords, wordings and numbers; a tone that adds "bright" or "quiet street", or a text that says "included" for a paid cost, passes.
- A planted word is checked in its exact form only. "רחוב שקט" (masculine) or "מואר" passes the check even when the word is forbidden.
- The length is an instruction only. A very short text may not fit every cost it must state; the costs come first.
