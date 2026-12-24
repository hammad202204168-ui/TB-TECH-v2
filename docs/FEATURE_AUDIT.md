# Feature audit

Leave-one-input-out on the open TREATS data (1,777 people, 117 TB), tested on the country not used for training. `delta` = AUC without the input minus AUC with it; the interval is a paired bootstrap (1000 resamples). **removable** = dropping it does not lower AUC by 0.005 or more, and either the coefficient is zero or the interval of delta includes 0. 117 cases is few, so this means *no evidence it helps*, not *proved useless*.

## Tier A  (pooled unseen-country AUC 0.606)

| input | coefficient | AUC without | delta | 95% interval of delta | removable |
|---|---|---|---|---|---|
| cough | 0.000 | 0.606 | +0.000 | +0.000 to +0.000 | **yes** |
| fever | 0.172 | 0.613 | +0.008 | -0.000 to +0.016 | **yes** |
| chestpain | 0.000 | 0.606 | +0.000 | +0.000 to +0.000 | **yes** |
| nightsweats | 0.088 | 0.611 | +0.005 | -0.002 to +0.011 | **yes** |
| weightlost | 0.534 | 0.610 | +0.004 | -0.017 to +0.021 | **yes** |
| cough_dur | 0.000 | 0.611 | +0.005 | -0.003 to +0.014 | **yes** |
| male | 0.834 | 0.560 | -0.046 | -0.076 to -0.013 | no |
| age_group | -0.310 | 0.536 | -0.069 | -0.122 to -0.016 | no |
| prior_tb | 0.099 | 0.607 | +0.001 | -0.006 to +0.008 | **yes** |

## Tier A+CRP  (pooled unseen-country AUC 0.678)

| input | coefficient | AUC without | delta | 95% interval of delta | removable |
|---|---|---|---|---|---|
| cough | 0.000 | 0.678 | +0.000 | -0.000 to +0.000 | **yes** |
| fever | 0.000 | 0.678 | +0.000 | -0.000 to +0.000 | **yes** |
| chestpain | 0.000 | 0.678 | +0.000 | -0.000 to +0.000 | **yes** |
| nightsweats | 0.193 | 0.682 | +0.005 | -0.006 to +0.014 | **yes** |
| weightlost | 0.430 | 0.680 | +0.003 | -0.003 to +0.008 | **yes** |
| cough_dur | 0.000 | 0.678 | +0.000 | -0.000 to +0.001 | **yes** |
| male | 1.054 | 0.596 | -0.081 | -0.144 to -0.020 | no |
| age_group | -0.324 | 0.665 | -0.013 | -0.048 to +0.018 | no |
| prior_tb | 0.000 | 0.678 | +0.000 | +0.000 to +0.000 | **yes** |
| crp_log2 | 0.456 | 0.668 | -0.010 | -0.031 to +0.008 | no |

## Tier A+CAD  (pooled unseen-country AUC 0.770)

| input | coefficient | AUC without | delta | 95% interval of delta | removable |
|---|---|---|---|---|---|
| cough | 0.000 | 0.774 | +0.003 | -0.005 to +0.012 | **yes** |
| fever | 0.022 | 0.771 | +0.000 | -0.000 to +0.001 | **yes** |
| chestpain | 0.000 | 0.772 | +0.002 | -0.001 to +0.006 | **yes** |
| nightsweats | 0.519 | 0.767 | -0.003 | -0.008 to +0.002 | **yes** |
| weightlost | 0.416 | 0.771 | +0.001 | -0.010 to +0.010 | **yes** |
| cough_dur | 0.034 | 0.773 | +0.002 | +0.000 to +0.004 | no |
| male | 0.646 | 0.751 | -0.020 | -0.036 to -0.003 | no |
| age_group | -0.458 | 0.719 | -0.051 | -0.087 to -0.016 | no |
| prior_tb | 0.000 | 0.770 | +0.000 | +0.000 to +0.000 | **yes** |
| cad | 0.458 | 0.594 | -0.176 | -0.224 to -0.129 | no |

## Tier A+CRP+CAD  (pooled unseen-country AUC 0.784)

| input | coefficient | AUC without | delta | 95% interval of delta | removable |
|---|---|---|---|---|---|
| cough | 0.000 | 0.782 | -0.002 | -0.011 to +0.008 | **yes** |
| fever | 0.000 | 0.784 | +0.000 | -0.000 to +0.000 | **yes** |
| chestpain | 0.000 | 0.784 | +0.000 | +0.000 to +0.000 | **yes** |
| nightsweats | 0.530 | 0.756 | -0.028 | -0.057 to -0.001 | no |
| weightlost | 0.492 | 0.783 | -0.000 | -0.014 to +0.011 | **yes** |
| cough_dur | 0.049 | 0.765 | -0.018 | -0.038 to -0.003 | no |
| male | 0.713 | 0.793 | +0.009 | -0.024 to +0.039 | **yes** |
| age_group | -0.369 | 0.753 | -0.031 | -0.058 to -0.002 | no |
| prior_tb | 0.000 | 0.758 | -0.025 | -0.049 to -0.005 | no |
| crp_log2 | 0.230 | 0.785 | +0.001 | -0.005 to +0.008 | **yes** |
| cad | 0.377 | 0.670 | -0.114 | -0.158 to -0.067 | no |

## Reading this

- Inputs with a zero coefficient in **every** tier (the sign constraint switched them off): `chestpain`, `cough`. Removing them from the model changes no prediction.
- The page still asks for them because clinicians record them (cough is also part of the WHO symptom screen shown in the report); they do not move the model risk band.
- In the symptom-only tier the only inputs whose removal clearly hurts (interval below 0) are `age_group` and `male`; no single symptom is distinguishable from noise there. The X-ray CAD score is the strongest single add-on (AUC falls by 0.11 to 0.18 without it).
- Night sweats, cough duration and prior TB matter only in the fullest tier (A+CRP+CAD). With 117 cases, treat per-symptom conclusions as weak.
