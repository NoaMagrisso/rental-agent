# Retrieval measurement against the planted words

183 listings, 15 queries, k = 5.

### All queries

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.45 | 0.08 | 0.70 |
| best_sentence | 0.44 | 0.08 | 0.64 |
| top_two_mean | 0.56 | 0.10 | 0.76 |

### Queries of kind: exact

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.93 | 0.16 | 1.00 |
| best_sentence | 0.73 | 0.13 | 1.00 |
| top_two_mean | 0.87 | 0.15 | 1.00 |

### Queries of kind: paraphrase

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.20 | 0.03 | 0.59 |
| best_sentence | 0.33 | 0.06 | 0.54 |
| top_two_mean | 0.47 | 0.08 | 0.77 |

### Queries of kind: same_root

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.47 | 0.08 | 0.67 |
| best_sentence | 0.40 | 0.07 | 0.57 |
| top_two_mean | 0.50 | 0.09 | 0.62 |

### Feature: bright

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.28 | 0.05 | 0.39 |
| best_sentence | 0.28 | 0.05 | 0.40 |
| top_two_mean | 0.24 | 0.05 | 0.42 |

### Feature: quiet

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.64 | 0.12 | 1.00 |
| best_sentence | 0.72 | 0.13 | 0.80 |
| top_two_mean | 0.80 | 0.15 | 1.00 |

### Feature: renovated

| variant | precision at 5 | recall at 5 | MRR |
|---|---|---|---|
| whole_text | 0.44 | 0.06 | 0.72 |
| best_sentence | 0.32 | 0.05 | 0.73 |
| top_two_mean | 0.64 | 0.09 | 0.85 |

### Every query: precision at 5

| feature | kind | query | chance | whole_text | best_sentence | top_two_mean |
|---|---|---|---|---|---|---|
| bright | exact | דירה מוארת | 0.14 | 0.80 | 0.60 | 0.60 |
| bright | same_root | דירה עם הרבה אור טבעי | 0.14 | 0.40 | 0.20 | 0.40 |
| bright | same_root | בית מלא אור | 0.14 | 0.20 | 0.40 | 0.00 |
| bright | paraphrase | שמש נכנסת לכל החדרים | 0.14 | 0.00 | 0.00 | 0.00 |
| bright | paraphrase | דירה שלא חשוך בה באמצע היום | 0.14 | 0.00 | 0.20 | 0.20 |
| quiet | exact | דירה שקטה | 0.15 | 1.00 | 1.00 | 1.00 |
| quiet | same_root | דירה שלווה, שאפשר לישון בה בשקט | 0.15 | 0.80 | 1.00 | 1.00 |
| quiet | same_root | רחוב שקט בלי תנועה | 0.15 | 0.80 | 0.40 | 0.60 |
| quiet | paraphrase | מקום רגוע בלי רעש מהרחוב | 0.15 | 0.40 | 0.80 | 0.80 |
| quiet | paraphrase | בלי רעש של מכוניות ושכנים | 0.15 | 0.20 | 0.40 | 0.60 |
| renovated | exact | דירה משופצת | 0.19 | 1.00 | 0.60 | 1.00 |
| renovated | same_root | דירה שעברה שיפוץ לאחרונה | 0.19 | 0.20 | 0.20 | 0.60 |
| renovated | same_root | אחרי שיפוץ מלא | 0.19 | 0.40 | 0.20 | 0.40 |
| renovated | paraphrase | הכל חדש אחרי חידוש יסודי | 0.19 | 0.20 | 0.40 | 0.60 |
| renovated | paraphrase | מטבח ואמבטיה חדשים, במצב מצוין | 0.19 | 0.40 | 0.20 | 0.60 |
