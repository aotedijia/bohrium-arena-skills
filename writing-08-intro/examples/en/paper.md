# Predicting immunotherapy response in hepatocellular carcinoma from single-cell immune profiles and clinical variables

## Abstract

Immune checkpoint inhibitors achieve objective response rates of 20%-30% in hepatocellular carcinoma,
leaving most patients without benefit. Current biomarkers rely on PD-L1 expression and tumour mutational
burden, whose discrimination is unstable across cohorts. We trained and validated a response model that
combines single-cell immune features with routine clinical variables in 1,248 patients treated with
anti-PD-1 therapy. The model reached an AUC of 0.86, compared with 0.71 for a PD-L1-only baseline. In an
external cohort of 312 patients the AUC was 0.83.

## 1 Introduction

(to be written)

## 2 Methods

### 2.1 Cohort

We retrospectively included 1,248 patients treated with anti-PD-1 monotherapy between 2019 and 2023, split
7:3 into training and internal validation sets, plus 312 patients from three centres for external
validation.

### 2.2 Single-cell profiling

Pre-treatment biopsies from 46 patients were profiled with 10x Genomics scRNA-seq; 128,430 cells passed
quality control and were clustered into 18 subsets. Exhaustion and interferon-response scores were used as
graph features.

### 2.3 Model

A gradient-boosted tree model used subset proportions, exhaustion scores and 12 clinical variables, tuned
with five-fold cross-validation. The baseline used PD-L1 expression only.

## 3 Results

### 3.1 Discrimination

The model reached an AUC of 0.86 (95% CI 0.83-0.89) on internal validation versus 0.71 (95% CI 0.67-0.75)
for the baseline. On external validation the AUC was 0.83, 0.14 above the baseline of 0.69.

### 3.2 Subgroups

In the PD-L1-low subgroup (n = 486) the model kept an AUC of 0.82 while the baseline fell to 0.58. In the
HBV-related subgroup the AUC was 0.87.

### 3.3 Feature contribution

Exhausted CD8+ T cell proportion and interferon-response score contributed most, adding 0.06 and 0.04 AUC
respectively; clinical variables added 0.03.

## 4 Figures and tables

Figure 1 Cell-type composition of the single-cell atlas.
Figure 2 ROC curves for training, internal and external validation.
Table 1 Baseline characteristics.
Table 2 Subgroup analysis.

## 5 Conclusion

Combining single-cell immune features with clinical variables improves response prediction and keeps
discrimination in PD-L1-low patients.
