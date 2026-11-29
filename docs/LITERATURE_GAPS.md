# Literature gaps and how TB TECH v2 answers them (v4.0)

Method: web search plus reading of open pages, October 2026. **Read** = the page text was opened and summarised. **Snippet** = only the search result was seen (page blocked or no abstract), so nothing beyond the title is claimed.

## Sources

| Source | Status | Main point (paraphrased) |
|---|---|---|
| [AI for TB screening and detection: from evidence to policy and implementation (Diagnostics 2026)](https://www.mdpi.com/2075-4418/16/8/1127) | read | CAD is the most mature tool; thresholds must be set locally against a sensitivity target; subgroup performance is uneven (prior TB, HIV, older age, children not covered); enriched datasets overstate accuracy; software updates and dataset shift cause drift; outcomes beyond accuracy and post-market monitoring are needed. |
| [Meta-analysis of AI software for TB on chest X-ray (J Thorac Dis)](https://jtd.amegroups.org/article/view/100658/html) | read | Pooled sensitivity 86-91%, specificity 59-80%; no product met the WHO target (90% / 70%); at 90% sensitivity specificity was about 60-64% for three products; thresholds differ by setting; few children. |
| [CAD in household contacts of RR-TB patients (Clin Infect Dis 2025)](https://academic.oup.com/cid/article/80/3/626/7925268) | read | Good for prevalent TB (AUC 0.87-0.91), poor for incident TB (0.60-0.65); few cases. |
| [AI for TB control: scoping review (J Glob Health 2025)](https://jogh.org/2025/jogh-15-04192) | read | 34 studies, mostly single-region retrospective; gaps: prospective validation, children, asymptomatic TB, low-income settings, cost-effectiveness, regulation. |
| [AI tools for TB diagnosis in resource-constrained countries: scoping review (2026)](https://www.sciencedirect.com/science/article/pii/S2949953426000044) | read | Data scarcity, no children, performance falls with age, prior TB, HIV; fixed cut-offs differ by site; poor integration with health systems; recommends local thresholds and recalibration. |
| [Cough-sound AI for TB: systematic review and meta-analysis (Frontiers 2026)](https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2026.1774125/full) | read | Pooled sensitivity about 91%, specificity about 89%, but high bias risk, very high heterogeneity, small studies look better, internal validation only. |
| [Cough-sound TB triage with speech foundation models (arXiv 2509.09746)](https://arxiv.org/html/2509.09746v1) | read | AUROC about 0.85 audio only, 0.92 with clinical data in one region; no subclinical TB; external validation needed. |
| [WHO: TB screening, rule out TB disease (people with HIV)](https://tbksp.who.int/en/node/2771) | read | Four-symptom screen at each visit; CRP above 5 mg/L after a positive symptom screen; CXR with or without CAD; molecular tests for selected groups. |
| [WHO: screening for undernutrition and structural risk factors](https://tbksp.who.int/en/node/3180) | read | Systematic screening recommended; lower BMI means higher TB risk; undernutrition alone does not make someone eligible for preventive treatment. |
| [Vendor summary of CAD software version study (qure.ai)](https://qure.ai/evidence/updated-ai-chest-x-ray-tools-outperform-prior-versions-and-meet-who-tb-triage-targets) | read (vendor page) | Newer versions performed better than older ones; accuracy lower in older patients and after prior TB; test on local data. Vendor-published, weigh accordingly. |
| [Deployable explainable TB X-ray system for low-resource settings (medRxiv 2026)](https://www.medrxiv.org/content/10.64898/2026.03.31.26349662v1) | read (preprint) | Offline DenseNet with Grad-CAM, public data only, no calibration or prospective study; reported metrics inconsistent. |
| [WhatsApp conversational platform for TB adherence (JMIR Formative 2026)](https://formative.jmir.org/2026/1/e85242) | read | Only 34% owned a WhatsApp-capable phone; engagement fell from 80% to 50%; non-randomised; SMS fallback needed. |
| [mHealth TB apps scoping review](https://telehealthandmedicinetoday.com/index.php/journal/article/view/659) | read | Most apps are education only; few support patient-provider communication or verification; call for core features and user-driven design. |
| [Vision-language models for acute TB (arXiv 2503.14538)](https://arxiv.org/abs/2503.14538) | read (abstract) | Claims about 97% precision; little detail on data or validation. Not relied on. |
| Concept-bottleneck models for TB triage under domain shift (Zenodo) | snippet | Title only. |
| Childhood TB scoring systems meta-analysis; Pakistan child-TB and CAD studies (PMC) | snippet | PMC pages blocked. No scoring chart was copied into the app. |
| Universal vs stratified CAD thresholds (Lancet Digital Health 2025); case-control CAD (Lancet Glob Health 2024) | snippet | Pages blocked. |

## Gaps and what TB TECH v2 4.0 does

| Gap | Built |
|---|---|
| One fixed cut-off fails across sites and subgroups | Validation tab: local cut-offs, apply as site thresholds, subgroup sensitivity/specificity (sex, age, HIV, prior TB) with a gap warning |
| WHO target (90% sensitivity, 70% specificity) rarely met | Validation checks the target at the 90%-sensitivity cut-off and says plainly if it is not met |
| Higher thresholds or lower thresholds change workload | Referral burden per 1000 screened and tests per TB found |
| Enriched samples overstate accuracy | Warning above 30% TB in the uploaded data |
| Drift after model, camera or population change | Drift monitor on saved visits (noise-corrected index, subgroup flag rates) and an audit log of threshold changes |
| Known weak groups for X-ray software | Cautions shown with an X-ray result for age 65+, earlier TB, HIV; evidence entries for the WHO-target result and for software updates |
| Contacts: CAD cannot predict who will get TB | Evidence note shown when contact is ticked |
| WHO pathway not visible to staff | Step list (four-symptom screen, CRP, X-ray, laboratory test) with done / next, never marking laboratory confirmation as done |
| Undernutrition and other risk groups | Risk-group chips (HIV, diabetes, contact, smoker, earlier TB, 65+, low BMI) and a WHO undernutrition evidence entry |
| Only 34% have a WhatsApp phone | SMS link beside WhatsApp, link works without an account |
| Report links live forever | Links expire (SHARE_DAYS, default 90) and can be turned off; PDF, number and link are deleted |
| Follow-up lost | Follow-up due list with overdue days and a calendar file |
| Children missing | Rule-based child mode (no model), clearly labelled |

## Found by the 1000-user simulation and fixed
1. A young man with only chest pain was labelled Higher; the symptom-only tier now caps that at Intermediate unless a WHO symptom is present.
2. The drift monitor called "shift" on random, unchanged mixes with fewer than 200 visits; the index is now corrected for sampling noise and tested for false alarms.
3. Saving a visit blocked the reply for the PDF; the PDF is now built after the reply.

## Not built (needs data, a partner or a licence)
- Cough-audio module: needs labelled recordings from your site and ethics approval.
- Incident-TB prediction for contacts: needs a follow-up cohort.
- Fully automatic WhatsApp sending: needs a WhatsApp Business API account; today the app opens WhatsApp or SMS with the message ready.
- Pakistan NTP / Pakistan Paediatric Association child scoring chart: the source page was blocked, so it was not copied. Send the chart and it can be added with tests.
- Prospective external validation of the models: needs your labelled local data (CSV with a `tb` column).
