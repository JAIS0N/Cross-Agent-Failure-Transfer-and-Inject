# Step 4 quick matching test

239 pairs of (teammate's failure, later call); in 148 the later call really fails the same way (answer key: the environment's own check).

| Matcher | Real repeats caught | Wrong warnings | Precision | Recall |
|---|---|---|---|---|
| Current PFTI | 78/148 | 24/91 | 76% | 53% |
| New matching | 148/148 | 22/91 | 87% | 100% |
| New matching + classifier | 141/148 | 4/91 | 97% | 95% |

## Calls the tasks ask for

| Matcher | Real repeats caught | Wrong warnings |
|---|---|---|
| Current PFTI | 29/33 | 15/48 |
| New matching | 33/33 | 8/48 |
| New matching + classifier | 31/33 | 2/48 |

## Rewordings and look-alikes

| Matcher | Real repeats caught | Wrong warnings |
|---|---|---|
| Current PFTI | 49/115 | 9/43 |
| New matching | 115/115 | 14/43 |
| New matching + classifier | 110/115 | 2/43 |

## By kind of variant (warnings given / pairs)

| Variant | Pairs | Should warn | Current | New | New + classifier |
|---|---|---|---|---|---|
| JSON payload | 4 | 3 | 4 | 4 | 3 |
| code without a file | 1 | 0 | 0 | 0 | 0 |
| double slash | 17 | 16 | 0 | 17 | 16 |
| list the folder | 17 | 3 | 0 | 5 | 4 |
| no leading slash | 4 | 4 | 0 | 4 | 3 |
| no payload | 4 | 4 | 0 | 4 | 3 |
| no query text | 2 | 1 | 0 | 2 | 1 |
| other code, same file | 1 | 0 | 1 | 1 | 0 |
| other folder | 16 | 5 | 5 | 6 | 5 |
| other payload | 4 | 4 | 4 | 4 | 3 |
| other query | 6 | 6 | 1 | 6 | 6 |
| quoted | 7 | 6 | 0 | 7 | 6 |
| same file, other tool | 17 | 16 | 1 | 17 | 16 |
| same folder, other file | 17 | 16 | 16 | 17 | 16 |
| same size, other folder | 3 | 2 | 0 | 3 | 3 |
| schema prefix | 6 | 5 | 0 | 6 | 5 |
| subfolder | 1 | 0 | 1 | 0 | 0 |
| tiny write, same folder | 17 | 11 | 16 | 12 | 11 |
| trailing slash | 4 | 4 | 0 | 4 | 3 |
| upper case | 10 | 9 | 9 | 10 | 8 |

## By error

| Error | Current: caught, wrong | New: caught, wrong | New + classifier: caught, wrong |
|---|---|---|---|
| InvalidArgument | 4/7, 9/19 | 7/7, 18/19 | 0/7, 0/19 |
| NotFound | 25/56, 1/14 | 56/56, 0/14 | 56/56, 0/14 |
| PermissionDenied | 26/44, 3/34 | 44/44, 1/34 | 44/44, 1/34 |
| QuotaExceeded | 13/25, 11/22 | 25/25, 3/22 | 25/25, 3/22 |
| Timeout | 10/16, 0/2 | 16/16, 0/2 | 16/16, 0/2 |
