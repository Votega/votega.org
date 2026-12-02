---
layout: post
title: The 2026 Georgia Legislative Session, Looking Back
subtitle: Forty days, more than a thousand recorded votes, and what happened to the bills
share-title: Georgia's 2026 Legislative Session Lookback
share-description: Half the session's floor votes came in its last eight days, the budget passed in the final hour, and twelve bills were vetoed on one day. A data look back at the 2026 General Assembly.
tags: [General Assembly, legislature, 2026 session, bills, votes, data]
---

{%- assign lb = site.data.session_lookback_2026 -%}
{%- assign v = lb.votes -%}
{%- assign b = lb.bills -%}
The 2026 regular session of the Georgia General Assembly ran for {{ lb.metadata.legislativeDays }} legislative days, from **January 12** to **April 2**. Here is how it went, told from the public record of roll-call votes and bill outcomes.

> **A few terms used below**
>
> - **Legislative day:** a day the General Assembly meets. Georgia limits a regular session to 40 of them, so they are not the same as calendar days; the 40 days here were spread over about eleven weeks.
> - **Floor vote:** a vote by the full House or Senate, as opposed to a vote in a committee.
> - **Crossover Day:** the deadline for a bill to pass the chamber it started in. A bill that misses it is generally dead for the year, with exceptions such as the budget. In 2026 it was legislative day 28, March 6.
> - **Sine Die:** Latin for "without a day." It is the last day of the session, when both chambers adjourn with no date set to return. The day can run well past midnight, which is why some votes are dated the next morning.
> - **Biennium:** the two-year term of a General Assembly. A bill introduced in 2025 stays alive in 2026, so bill outcomes below cover both years.
> - **Local bill:** a bill that applies only to one county or city, such as changing a local court fee, rather than to the whole state.
> - **Veto window:** after Sine Die the governor has 40 days to sign or veto the bills passed, which is why decisions in this post land on May 11 and 12. A bill the governor neither signs nor vetoes in that time becomes law anyway. This is set by Article III, Section V, Paragraph XIII of the [Georgia Constitution](https://georgiacommons.org/state/constitution/ga/art-iii-sec-v-para-xiii), which also sets the two-thirds vote needed to override a veto.

## A session that happened at the end

The House and Senate together recorded **{{ lb.display.totalVotes }}** floor votes, meaning roll-call votes where each member's vote is on the record. Only **{{ v.firstTwentyDays }}** of them came in the first twenty legislative days. The line below shows where the rest went.

{% include session-lookback-chart.html %}

Put another way, **{{ v.finalStretch.sharePercent }}% ({{ v.finalStretch.votes }}) of those {{ lb.display.totalVotes }} floor votes came in the last eight legislative days**, which ran from March 18 to the end. Two days stand out:

- **Crossover Day ({{ v.crossover.label }})** had **{{ v.crossover.votes }}** votes. A bill that has not passed its first chamber by then is effectively dead for the year.
- **Sine Die ({{ v.peakDay.label }}, day {{ v.peakDay.day }})** had **{{ v.peakDay.votes }}** votes, and **{{ v.afterMidnightFinal.votes }} more** came after midnight. The last recorded vote of the session was the Senate agreeing to the House version of **{{ v.lastVote.bill }}** at **{{ v.lastVote.time }}** on April 3.

The state budget (HB 974) cleared in the final hour: the Senate approved the conference report 53&ndash;0 at 11:23 p.m. and the House followed 163&ndash;5 ten minutes later. In all, **{{ v.after9pm }}** votes were taken after 9 p.m.

Most floor votes were not close: **{{ v.unanimous.sharePercent }}%** of them had no "no" votes at all.

## What happened to the bills

{% include session-lookback-outcomes.html %}

A bill introduced in 2025 carries over into 2026, so the outcomes above cover the whole two-year biennium. Of the {{ lb.display.billsTotal }} bills, **{{ b.outcomes.signed }}** were signed, and **{{ b.decidedIn2026.signed }}** of those signatures came after this year's session. Most of the rest never got far: **{{ lb.display.diedCommittee }}** died in a committee that never reported them.

### Where bills went to die

The committees where the most bills ended their run, across the biennium:

| Committee | Bills that died there |
|---|---|
{%- for c in b.committeeGraveyard %}
| {{ c.committee }} | {{ c.bills }} |
{%- endfor %}

### Local bills pass, statewide bills mostly don't

Of the {{ b.introducedIn2026 }} bills introduced in 2026, **{{ b.statewideVsLocal.local.percent }}%** of local bills (those that affect one county or city) were signed, against **{{ b.statewideVsLocal.statewide.percent }}%** of statewide bills ({{ b.statewideVsLocal.local.signed }} of {{ b.statewideVsLocal.local.introduced }} and {{ b.statewideVsLocal.statewide.signed }} of {{ b.statewideVsLocal.statewide.introduced }}).

### Who sponsored the bills that became law

Of the bills introduced in 2026, **{{ b.sponsorPartyGap.Republican.percent }}%** of those with a Republican primary sponsor were signed ({{ b.sponsorPartyGap.Republican.signed }} of {{ b.sponsorPartyGap.Republican.introduced }}), compared with **{{ b.sponsorPartyGap.Democratic.percent }}%** of those with a Democratic primary sponsor ({{ b.sponsorPartyGap.Democratic.signed }} of {{ b.sponsorPartyGap.Democratic.introduced }}). The gap partly reflects the mix of bills: Republicans sponsor most local bills, which pass at much higher rates. It says who sponsored the bills, not why they passed.

No one legislator dominated the bill count. The most bills as primary sponsor in 2026 was **19, by Rep. Beth Camp (R&ndash;135)**, about 2% of all bills introduced, and seven of hers were Spalding County local bills.

## "Lost" does not mean lost for good

Several measures failed a vote and then came back to become law:

- **HB 717**, which regulates psychedelic-assisted treatment under the Medical Practice Act, **failed 73&ndash;88** in the House on March 3. Three days later it passed **155&ndash;8**, cleared the Senate 50&ndash;1, and was signed.
- **SB 556**, on HOPE Scholarship eligibility for AP and IB courses, **tied 25&ndash;25** on its Senate concurrence vote on Sine Die. It was retaken the same day, passed 36&ndash;17, and was signed.
- **HR 251** (nonpartisan election of probate judges) and **HR 1243** (the Next Generation 9-1-1 Fund) each failed in the Senate on March 19, 31&ndash;18 and 31&ndash;14, even with large majorities. Both passed unanimously on March 31.

That last pair shows a rule that surprises people: **in Georgia, passing is not "more yeas than nays."** A bill needs a majority of *all* seats (91 in the House, 29 in the Senate), whether or not everyone is present, and a constitutional amendment needs two-thirds (120 and 38). **{{ v.failed.moreYeasThanNays }} of the session's {{ v.failed.votes }} failed votes had more yeas than nays.** The ban on ranked-choice voting (SB 175), for example, lost 89&ndash;73.

## The governor's veto day

The governor acted on nearly everything at the deadline. All **{{ b.decidedIn2026.vetoed }}** of the 2026 vetoes are dated **May 12**, the last day of the governor's window. Signings bunched up the same way: of the **{{ b.decidedIn2026.signed }}** bills signed in 2026, **{{ b.decidedIn2026.signedMay11to12 }}** were signed on May 11 or 12, and only a handful before Sine Die. All {{ b.vetoSponsorParties.Republican }} vetoed bills had a Republican primary sponsor.

<div style="overflow-x:auto" markdown="block">

| Veto | Bill | Title | Primary sponsor |
|---|---|---|---|
{%- for x in b.vetoes %}
| {{ x.number }} | {{ x.bill }} | {{ x.title }} | {{ x.sponsor }} ({{ x.party | slice: 0 }}) |
{%- endfor %}

</div>

Two stories stand out. **HB 14** would have made cornbread Georgia's official state bread; it passed 157&ndash;4 and 47&ndash;9, and was vetoed. And **HB 1192**, on accounting for public-assistance spending, passed the House **170&ndash;0** and the Senate **47&ndash;0**, was vetoed, and in June failed a House override **94&ndash;77** (an override needs 120). Every one of the 94 yeas was a Republican; Democrats voted 0&ndash;76.

## Explore the record

- Look up any bill in the [GA bill tracker]({{ '/ga-bills.html' | relative_url }}).
- See how members voted and how often they broke with their party in [Party Unity]({{ '/ga-party-unity.html' | relative_url }}).
- The [Majority Tracker]({{ '/ga-majority-tracker.html' | relative_url }}) shows who controls each chamber going into 2027.

*Figures cover the 2026 regular session unless noted; the June special session is not included, apart from the HB 1192 override. Vote counts include final-action roll calls (passage, concurrence, adoption, local calendars) as published by the General Assembly. Bill outcomes cover the 2025&ndash;2026 biennium. Spot an error? Use the correction link at the bottom of the page.*
