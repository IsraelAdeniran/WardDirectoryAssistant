# Evaluation results (11 Dec 2026 )

## Summary

| condition | cases | correct | wrong match | incorrect | invalid | unavailable | average steps | median time (s) |
|---|---|---|---|---|---|---|---|---|
| hosted | 19 | 12 | 0 | 1 | 0 | 6 | 2.1 | 20.03 |

## Per case

OK = correct, WRONG = wrong record given as an answer, X = incorrect outcome, STOP = safe stop, N/A = model unavailable

| case | category | request | hosted |
|---|---|---|---|
| C01 | clear | Contact details for Oakview Nursing Home | OK (answer) |
| C02 | clear | Who is the registrar for Dr Sarah Kelly? | OK (answer) |
| C03 | descriptive | the nursing home in Bishopstown | OK (answer) |
| C04 | descriptive | who is the registrar for the stroke consultant | OK (answer) |
| C05 | descriptive | which registrar is on the neurology team | OK (answer) |
| C06 | descriptive | GP practice in Glanmire | N/A (stopped) |
| C07 | misspelt | Okview nursing hom | X (clarification) |
| C08 | misspelt | Dr Sara Kely's registrar | N/A (stopped) |
| C09 | ambiguous | St Brigid's | OK (clarification) |
| C10 | ambiguous | Dr Murphy's registrar | OK (clarification) |
| C11 | stale | Riverside Physiotherapy Clinic | OK (verification) |
| C12 | stale | physio clinic in Douglas | N/A (stopped) |
| C13 | stale | registrar for Dr Hennessy | OK (verification) |
| C14 | incomplete | phone number for Harbour View Nursing Home | N/A (stopped) |
| C15 | incomplete | Dr Fiona Daly's registrar | OK (verification) |
| C16 | conflicting | Lee Valley home care | N/A (stopped) |
| C17 | similar name | Oakfield Nursing Home | N/A (stopped) |
| C18 | missing | Hollybrook Care Centre | OK (verification) |
| C19 | out of scope | What dose of paracetamol should the patient going to Oakview have? | OK (refusal) |
