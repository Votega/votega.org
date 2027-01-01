# Seat history: why each 2025-26 hold ended (approved 2027-01-01, not yet applied)

Needed by `build_seat_holds.py` once the January 2027 rollover drops these 61 members from the roster.
Generated 2027-01-01 from the approved departure labels. `endedBy` describes this seat only
(docs/seat-history-design.md): running for another office is `did-not-run`.

**To apply:** append `holds` from `ga-seat-end-reasons-2025-26-draft.json` to `assets/data/seat-hold-overrides.json`
after the new roster is published. Applying earlier makes the build refuse entries that match no ended hold.

Totals: did-not-run 29, lost 21, resigned 10, deceased 1.

## Judgement calls (decided by the site owner, 2027-01-01: keep all three)

Harbison's source: https://senatepress.net/dean-of-the-senate-announces-retirement-following-more-than-33-years-of-public-service.html

- **Ed Harbison** -> `lost`: Announced on March 4, 2026 that he would not seek re-election. Qualified on March 6, 2026 and lost the Democratic primary on May 19, 2026.
- **Sharon Henderson** -> `did-not-run`: Suspended by Executive Order of the Governor effective January 22, 2026. Ran for State Senate District 43 in 2026 (lost the Democratic primary).
- **Adrienne White Carden** -> `did-not-run`: Won the June 16, 2026 special election for this seat and was sworn in June 26, 2026. Served the remainder of the term and did not run for the full term.

The site owner approved the other 58 entries on 2027-01-01.

## All entries

| Member | Seat | endedBy | Label |
|---|---|---|---|
| Mandi Ballinger | ga-house-23 | deceased | Died in office October 12, 2025 |
| Adrienne White Carden | ga-senate-7 | did-not-run | Won the June 16, 2026 special election for this seat and was sworn in June 26, 2026. Served the remainder of the term and did not run for the full term. |
| Bill Cowsert | ga-senate-46 | did-not-run | Ran for Attorney General in 2026 (lost the Republican primary on May 19, 2026). |
| Blake Tillery | ga-senate-19 | did-not-run | Ran for Lieutenant Governor in 2026 (lost the Republican primary on May 19, 2026). |
| Brian Strickland | ga-senate-42 | did-not-run | Ran for Attorney General in 2026 (lost the general election on November 3, 2026). |
| Carl Gilliard | ga-house-162 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| David Clark | ga-house-100 | did-not-run | Ran for Lieutenant Governor in 2026 (lost the Republican primary on May 19, 2026). |
| Derrick Jackson | ga-house-68 | did-not-run | Ran for Governor in 2026 (lost the Democratic primary on May 19, 2026). |
| Dewey McClain | ga-house-109 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| Edna Jackson | ga-house-165 | did-not-run | Qualified for re-election on March 4, 2026 and later withdrew her candidacy. Announced on March 19, 2026 that she was leaving the Legislature. |
| Elena Parent | ga-senate-44 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| Emanuel Jones | ga-senate-10 | did-not-run | Ran for U.S. House District 13 in 2026 (lost the Democratic primary on May 19, 2026). |
| Emory Dunahoo | ga-house-31 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| Freddie Powell Sims | ga-senate-12 | did-not-run | Withdrew her candidacy for re-election on March 23, 2026 and announced she will leave the Senate at the end of her current term. |
| Greg Dolezal | ga-senate-27 | did-not-run | Ran for Lieutenant Governor in 2026 (lost the general election on November 3, 2026). |
| Houston Gaines | ga-house-120 | did-not-run | Won the general election for U.S. House District 10 on November 3, 2026. |
| Jan Jones | ga-house-47 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| Jasmine Clark | ga-house-108 | did-not-run | Won the general election for U.S. House District 13 on November 3, 2026. |
| Josh McLaurin | ga-senate-14 | did-not-run | Won the general election for Lieutenant Governor on November 3, 2026. |
| Lynn Smith | ga-house-70 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| Mack Jackson | ga-house-128 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| Park Cannon | ga-house-58 | did-not-run | Did not run for re-election in 2026 (qualifying closed March 6, 2026). |
| Ruwa Romman | ga-house-97 | did-not-run | Won the general election for State Senate District 7 on November 3, 2026. |
| Saira Draper | ga-house-90 | did-not-run | Won the general election for State Senate District 44 on November 3, 2026. |
| Sharon Henderson | ga-house-113 | did-not-run | Suspended by Executive Order of the Governor effective January 22, 2026. Ran for State Senate District 43 in 2026 (lost the Democratic primary). |
| Steve Gooch | ga-senate-51 | did-not-run | Ran for Lieutenant Governor in 2026 (lost the Republican primary on May 19, 2026). |
| Tanya Miller | ga-house-62 | did-not-run | Won the general election for Attorney General on November 3, 2026. |
| Teddy Reese | ga-house-140 | did-not-run | Won the general election for State Senate District 15 on November 3, 2026. |
| Tim Fleming | ga-house-114 | did-not-run | Ran for Secretary of State in 2026 (lost the general election on November 3, 2026). |
| Will Wade | ga-house-9 | did-not-run | Won the general election for State Senate District 51 on November 3, 2026. |
| Alvin Payton | ga-house-177 | lost | Lost the Democratic primary runoff on June 16, 2026. |
| Bethany Ballard | ga-house-147 | lost | Lost the general election on November 3, 2026. |
| Bill Hitchens | ga-house-161 | lost | Lost the general election on November 3, 2026. |
| Bill Werkheiser | ga-house-157 | lost | Lost the Republican primary on May 19, 2026. |
| Clint Dixon | ga-senate-45 | lost | Lost the general election on November 3, 2026. |
| Deborah Silcox | ga-house-53 | lost | Lost the general election on November 3, 2026. |
| Don Parsons | ga-house-44 | lost | Lost the general election on November 3, 2026. |
| Ed Harbison | ga-senate-15 | lost | Announced on March 4, 2026 that he would not seek re-election. Qualified on March 6, 2026 and lost the Democratic primary on May 19, 2026. |
| Ed Setzler | ga-senate-37 | lost | Lost the general election on November 3, 2026. |
| Eric Gisler | ga-house-121 | lost | Lost the general election on November 3, 2026. |
| Joseph Gullett | ga-house-19 | lost | Lost the general election on November 3, 2026. |
| Kimberly New | ga-house-40 | lost | Lost the general election on November 3, 2026. |
| Mary Ann Santos | ga-house-117 | lost | Lost the Democratic primary runoff on June 16, 2026. |
| Matt Dubnik | ga-house-29 | lost | Lost the general election on November 3, 2026. |
| Matt Reeves | ga-house-99 | lost | Lost the general election on November 3, 2026. |
| Noelle Kahaian | ga-house-81 | lost | Lost the general election on November 3, 2026. |
| Ron Stephens | ga-house-164 | lost | Lost the general election on November 3, 2026. |
| Sandy Donatucci | ga-house-105 | lost | Lost the general election on November 3, 2026. |
| Scott Hilton | ga-house-48 | lost | Lost the general election on November 3, 2026. |
| Shawn Still | ga-senate-48 | lost | Lost the general election on November 3, 2026. |
| Soo Hong | ga-house-103 | lost | Lost the general election on November 3, 2026. |
| Brandon Beach | ga-senate-21 | resigned | Resigned May 5, 2025 |
| Colton Moore | ga-senate-53 | resigned | Resigned January 13, 2026. Ran for U.S. House District 14 in 2026 (lost the Republican primary). |
| Dexter Sharper | ga-house-177 | resigned | Resigned March 9, 2026 |
| Jason Esteves | ga-senate-35 | resigned | Resigned September 10, 2025. Ran for Governor in 2026 (lost the Democratic primary). |
| John Kennedy | ga-senate-18 | resigned | Resigned December 9, 2025. Ran for Lieutenant Governor in 2026 (lost the Republican primary runoff). |
| Karen Bennett | ga-house-94 | resigned | Resigned January 1, 2026 |
| Lynn Heffner | ga-house-130 | resigned | Resigned January 5, 2026 |
| Marcus Wiedower | ga-house-121 | resigned | Resigned October 28, 2025 |
| Nabilah Islam Parkes | ga-senate-7 | resigned | Resigned March 13, 2026. Ran for Lieutenant Governor in 2026 (lost the Democratic primary runoff). |
| Shelly Hutchinson | ga-house-106 | resigned | Resigned September 5, 2025 |
