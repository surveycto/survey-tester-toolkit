# Mini household survey - paper questionnaire (enumerator copy)

Example instrument, version 2 of 21 Oct 2026. Fictional content written for testing; the places, codes and
households are invented. This document describes the intended logic.

## General instructions to the enumerator

- Ask every question in order unless a skip instruction tells you to go elsewhere.
- Every question must be answered unless it is marked (optional).
- Codes: Yes = 1, No = 0. "Other" = 96 wherever it appears.
- Write names as the person gives them, first name and surname. Letters, spaces, apostrophes (') and hyphens
  (-) are allowed, for example: Mary-Jane O'Neill. Do not use parentheses or digits in a name.
- If the respondent wants to stop part way through the interview, answer No at the "continue" question at the
  end of the section you are in (B6, C6, D5 or E8). The remaining sections are then not asked (not
  applicable), and the interview goes to Section G, where you record G1 = 2 Partly completed.
- Where a question gives a range in its hint, an answer outside that range cannot be entered.

---

## SECTION A. COVER, VISIT AND CONSENT

**A0 (instruction, read silently).** Before you knock, check the household ID on your listing sheet. Read
the consent statement in A12 exactly as written. Do not start Section B until the respondent has said yes.

**A1. Enumerator code.**
Hint: your 3-digit code, 101 to 150.

**A2. District.**
1 Kalunga - 2 Mpandwe - 3 Tinde

**A3. Village.**
Only the villages of the district chosen in A2 are listed.
Kalunga: 101 Chisanga, 102 Mulilo - Mpandwe: 103 Kapiri Lodge, 104 Nkwazi - Tinde: 105 Lumbwe

**A4. The village list says this village is in [ward] ward. Is that correct?**
(The ward is filled in from the village list on the device.)
1 Yes - 0 No
Hint: if No, continue the interview and tell your supervisor afterwards.

**A5. Household ID.**
Hint: the village code, a hyphen, then the 3-digit household number from the listing sheet, for example
103-027. The first three digits must be the village code chosen in A3.

**A6. Which visit is this to the household?**
1 First visit - 2 Second visit - 3 Third visit

**A7. Date of this visit.**
Hint: cannot be later than today.

**A8. Time you arrived at the household.**

**A9. Is there an adult household member at home who can answer questions about the household?**
1 Yes - 0 No
If Yes, go to A12.

**A10. Result of this visit.** (Ask only if A9 = No.)
1 No one at home - 2 No adult member at home - 3 Household asked to come back later - 4 Dwelling empty or
destroyed

**A11. Will you visit this household again?** (Ask only if A9 = No and this is a first or second visit,
A6 = 1 or 2.)
1 Yes - 0 No
After A10 (and A11 if asked), the visit ends: go to the END of the questionnaire and save the form.

**A12. Consent.** Read: "We are collecting information about households in this area for a study. The
interview takes about 20 minutes. You may refuse any question and stop at any time. Do you agree to
take part?"
1 Yes - 0 No
If Yes, go to Section B.

**A13. Main reason for refusing.** (Ask only if A12 = No.)
1 No time - 2 Not interested - 3 Does not trust the study - 4 Household head not present to agree
After A13, go to the END of the questionnaire and save the form.

---

## SECTION B. HOUSEHOLD ROSTER

**B0. How many people live in this household? Include everyone who usually eats and sleeps here, including
yourself.**
Hint: 1 to 20 people.

Ask B1 to B5 for each person, one person at a time, starting with the household head.

| No. | Question | Answers and hints |
|---|---|---|
| B1 | What is the name of person [number]? | Hint: first name and surname, up to 40 characters. Letters, spaces, apostrophes and hyphens only. |
| B2 | Is [name] male or female? | 1 Male - 2 Female |
| B3 | How old is [name] in completed years? | Hint: 0 to 99. Write 0 for a baby under one year. |
| B4 | What is [name]'s relationship to the household head? | 1 Head - 2 Wife or husband - 3 Son or daughter - 4 Grandchild - 5 Parent - 6 Other relative - 7 Not related. Person 1 is the head, so B4 is 1 for person 1. |
| B5 | What is [name]'s current marital status? | Ask only if [name] is 12 years or older. 1 Never married - 2 Married or living together - 3 Divorced or separated - 4 Widowed |

**B6. Is the respondent willing to continue the interview?**
1 Yes - 0 No
If No, go to Section G.

---

## SECTION C. DWELLING

**C1. What is the main material of the roof of the main dwelling?**
1 Grass or thatch - 2 Iron sheets - 3 Clay tiles - 4 Asbestos sheets - 96 Other (specify)

**C1o. Other roof material, specify.** (Ask only if C1 = 96.)
Hint: up to 40 characters. Write what the respondent says.

**C2. How many rooms does the household use for sleeping?**
Hint: 1 to 10 rooms.

**C3. What is the main source of drinking water for the household?**
1 Piped into dwelling or yard - 2 Public tap - 3 Borehole - 4 Protected well - 5 Unprotected well -
6 River, dam or stream - 7 Rainwater

**C4. What does the household use for lighting? (Select all that apply.)**
1 Electricity from the grid - 2 Solar panel or solar lamp - 3 Paraffin lamp - 4 Torch with batteries -
5 Candles - 6 None
Hint: if "None" is selected, no other answer can be selected.

**C5. Does the household own this dwelling?**
1 Yes - 0 No

**C6. Is the respondent willing to continue the interview?**
1 Yes - 0 No
If No, go to Section G.

---

## SECTION D. WORK IN THE LAST 7 DAYS

Ask D1 to D4 for every household member aged 14 years or older (B3 = 14 or more), in roster order. Skip
members younger than 14.

| No. | Question | Answers, hints and skips |
|---|---|---|
| D1 | In the last 7 days, did [name] do any work for pay, for profit, or on the family farm or business, even for one hour? | 1 Yes - 0 No. If No, go to D4. |
| D2 | What was [name]'s main work in the last 7 days? | 1 Farming own or family land - 2 Looking after livestock - 3 Casual labour on another farm - 4 Own business or trading - 5 Paid job with an employer |
| D3 | How many hours did [name] work in total in the last 7 days? | Hint: 1 to 84 hours. Then go to the next member. |
| D4 | What is the main reason [name] did not work in the last 7 days? (Ask only if D1 = No.) | 1 In school or training - 2 Housework or caring for family - 3 Sick or injured - 4 Looked for work but found none - 5 Too old or unable to work |

**D5. Is the respondent willing to continue the interview?** (Ask once, after the last member.)
1 Yes - 0 No
If No, go to Section G.

---

## SECTION E. WOMEN'S MODULE

**E0 (enumerator).** Look at the roster. If no woman aged 15 to 49 lives in the household (B2 = 2 and B3 from
15 to 49), skip E1 to E7 and go to E8. The device tells you this.

**E1. Select the woman who will answer this section.**
Hint: the list shows only women aged 15 to 49. If there is more than one, select the eldest.
The device accepts any woman in the list; choosing the eldest is left to you.

**E2. Is [respondent] available to be interviewed now?**
1 Yes - 0 No
If No, go to E8.

**E3. Read to [respondent]: "I would like to ask you a few questions about yourself. You may refuse any
question. Do you agree?"**
1 Yes - 0 No
If No, go to E8.

**E4. How many children have you given birth to who were born alive?**
Hint: 0 to 15.

**E5. Who usually decides how the money that you earn is used?**
1 Mainly me - 2 Mainly my husband or partner - 3 Me and my husband or partner jointly - 4 Someone else -
5 I do not earn money
Ask E5 of every woman who agreed in E3, whatever her marital status.

**E6. Does your husband or partner know how much money you earn?** (Ask only if the respondent is married
or living together, B5 = 2. Ask it even if she answered E5 = 5, I do not earn money.)
1 Yes - 0 No

**E7. Do you have a mobile phone that you use yourself?**
1 Yes - 0 No

**E8. Ask the household respondent: is the respondent willing to continue the interview?** (Ask whether or not
the woman's questions E1 to E7 were asked.)
1 Yes - 0 No
If No, go to Section G.

---

## SECTION F. CROPS

**F1. In the last farming season, did the household grow any crops?**
1 Yes - 0 No
If No, go to Section G.

**F2. What was the main crop?**
1 Maize - 2 Groundnuts - 3 Cassava - 4 Beans - 5 Sorghum - 96 Other (specify)

**F2o. Other main crop, specify.** (Ask only if F2 = 96.)
Hint: up to 40 characters. Write what the respondent says.

**F3. On how many separate plots did the household grow crops?**
Hint: 1 to 5 plots.

**F4. How many 50 kg bags of the main crop did the household harvest?**
Hint: 0 to 500 bags. Use a decimal for part of a bag, for example 2.5.

**F5. Did the household sell any of the main crop?** (Ask only if the harvest in F4 is more than 0. If F4 = 0,
go to Section G.)
1 Yes - 0 No
If No, go to Section G.

**F6. How many 50 kg bags of the main crop did the household sell?**
Hint: more than 0 and not more than the harvest in F4. Use a decimal for part of a bag.

---

## SECTION G. END OF INTERVIEW

Ask Section G only if the interview went ahead (A12 = Yes).

**G1. Result of the interview.**
1 Completed - 2 Partly completed
Hint: if the respondent stopped part way (a No at B6, C6, D5 or E8), the result must be 2 Partly completed.

**G2. Enumerator comments. (optional)**

**END.** Thank the respondent. Save the form. (Visits that ended at A11 or A13 also end here.)
