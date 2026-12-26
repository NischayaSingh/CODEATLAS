# How well the risk score predicts bugs

The first risk score was a judgement. On 26 December 2026 it was compared with what happened later in seven open-source Python projects, and changed where the comparison did not support it.

## Method

- **Projects:** Flask, Healthchecks, NetBox, Paperless-ngx, Redash, Starlette and Wagtail.
- **Snapshots:** each project as it was on 1 July 2021, 1 January 2023 and 1 July 2024. That gives 28,605 functions, not counting tests.
- **Score:** what CodeAtlas says about changing each function, using only the code and history up to that day.
- **Outcome:** whether a later commit that fixes a bug changed that function. This is true for 1,213 of them, from 1,060 fixes. Commits were taken as fixes by their messages. In a sample read by hand, 90% really were.

## Result

| | Low | Medium | High |
| --- | --- | --- | --- |
| Earlier score: functions later fixed | 4.0% | 6.9% | 3.3% |
| Score now: functions later fixed | 2.7% | 10.0% | 18.4% |

The ranking measure (AUC, where 0.5 is a coin toss and 1 is perfect) rose from 0.58 to 0.71, averaged over the projects. It rose in every project.

| Project | Earlier | Now |
| --- | --- | --- |
| Flask | 0.57 | 0.71 |
| Healthchecks | 0.59 | 0.68 |
| NetBox | 0.61 | 0.72 |
| Paperless-ngx | 0.64 | 0.72 |
| Redash | 0.43 | 0.68 |
| Starlette | 0.62 | 0.72 |
| Wagtail | 0.58 | 0.71 |

## What changed

- **"No test was found that reaches it" adds no points.** Functions without a test were fixed about as often as the others, 4.1% against 4.7%, so the points mostly added noise. Among functions of 30 lines or more, those without a test were fixed more often (16.3% against 11.3%), but that group was not enough to set points by. The report still names every missing test, because it makes a change harder to check.
- **Recent changes count.** One commit to a function in the last year adds 10 points, two or more add 20. This needs Git history on the computer. The hosted version has none, and reaches 0.69 without it.
- **Length counts.** A function of 15 lines adds 15 points, one of 30 lines adds 25.

## What this does not show

- The score is a guide, not a forecast. Four in five functions rated High were not fixed later.
- Length alone ranks later fixes better than the whole score does (0.74). The rest of the score answers another question: how much else is hit if a change goes wrong. The study could not test that part.
- In Healthchecks, Medium and High did equally well. In Redash, High did no better than Low, on 49 functions.
- The points were chosen on these same projects, so expect somewhat less on others.
- Only Python projects and single functions were measured. Diffs, Java, TypeScript, Solidity, COBOL and FORTRAN were not.
- "Later fixed" is not the same as "had a bug": some bugs are never found, and fixes also touch healthy code.
