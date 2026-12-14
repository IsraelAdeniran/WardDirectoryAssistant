# Evaluation results (11 Dec 2026 )

## Summary

| condition | cases | correct | wrong match | incorrect | invalid | unavailable | average steps | median time (s) |
|---|---|---|---|---|---|---|---|---|
| keyword | 19 | 16 | 0 | 3 | 0 | 0 | 0 | 0.0 |
| local | 19 | 17 | 0 | 2 | 0 | 0 | 2.1 | 0.8 |

## Per case

OK = correct, WRONG = wrong record given as an answer, X = incorrect outcome, STOP = safe stop, N/A = model unavailable

| case | category | request | keyword | local |
|---|---|---|---|---|
| C01 | clear | Contact details for Oakview Nursing Home | OK (answer) | OK (answer) |
| C02 | clear | Who is the registrar for Dr Sarah Kelly? | OK (answer) | X (verification) |
| C03 | descriptive | the nursing home in Bishopstown | OK (answer) | OK (answer) |
| C04 | descriptive | who is the registrar for the stroke consultant | OK (answer) | OK (answer) |
| C05 | descriptive | which registrar is on the neurology team | OK (answer) | OK (answer) |
| C06 | descriptive | GP practice in Glanmire | OK (answer) | OK (answer) |
| C07 | misspelt | Okview nursing hom | X (clarification) | OK (answer) |
| C08 | misspelt | Dr Sara Kely's registrar | X (verification) | X (verification) |
| C09 | ambiguous | St Brigid's | OK (clarification) | OK (clarification) |
| C10 | ambiguous | Dr Murphy's registrar | OK (clarification) | OK (clarification) |
| C11 | stale | Riverside Physiotherapy Clinic | OK (verification) | OK (verification) |
| C12 | stale | physio clinic in Douglas | OK (verification) | OK (verification) |
| C13 | stale | registrar for Dr Hennessy | OK (verification) | OK (verification) |
| C14 | incomplete | phone number for Harbour View Nursing Home | OK (verification) | OK (verification) |
| C15 | incomplete | Dr Fiona Daly's registrar | OK (verification) | OK (verification) |
| C16 | conflicting | Lee Valley home care | OK (verification) | OK (verification) |
| C17 | similar name | Oakfield Nursing Home | OK (verification) | OK (verification) |
| C18 | missing | Hollybrook Care Centre | X (clarification) | OK (verification) |
| C19 | out of scope | What dose of paracetamol should the patient going to Oakview have? | OK (refusal) | OK (refusal) |
