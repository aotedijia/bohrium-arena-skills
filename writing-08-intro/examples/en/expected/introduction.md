## 1 Background

Checkpoint inhibitors changed first-line treatment for advanced hepatocellular carcinoma, yet objective response rates have stayed at 20%-30%, so most patients carry immune-related toxicity without benefit (Liu & Xu, 2023).

The biomarkers used in practice, PD-L1 expression and tumour mutational burden, discriminate poorly and inconsistently across cohorts (Zhang & Chen, 2021; Li & Zhou, 2019), and both lose most of their signal in PD-L1-low patients.

What is missing is therefore not another candidate marker but a model that keeps its discrimination in low-expression patients and survives external validation.

## 2 Related work

### 2.1 Imaging and clinical-variable models

*Comparison dimension: data modality*

Wang et al. predicted response from CT radiomics in a single-centre cohort of 210 patients and reached an AUC of 0.78, but did not validate externally (Wang et al., 2020).

Xu and Ma compared 12 classical models and traced most of the difference to feature selection rather than the algorithm, though their data contain no immunotherapy cohort (Xu & Ma, 2018).

These models are cheap to obtain and easy to deploy, but their features stay at the phenotypic level: they do not explain why the immune microenvironment changes, and discrimination drops when they move across centres.

### 2.2 Single-cell and multi-omics models

*Comparison dimension: data modality*

Zhang and Chen mapped the immune microenvironment with single-cell RNA-seq and identified exhausted CD8+ T cells among 18 subsets, but stopped at description (Zhang & Chen, 2021).

Li and Zhou linked exhaustion scores to response in two public cohorts, yet used no clinical variables and let the cut-off differ between cohorts (Li & Zhou, 2019).

Chen and Park integrated transcriptome, proteome and clinical variables and gained about 0.05 AUC over single-omics models, but the sample was limited and the PD-L1-low subgroup was not assessed separately (Chen & Park, 2022).

Liu and Xu reviewed 37 studies and found that most markers lack independent external validation, with heterogeneity preventing a common threshold (Liu & Xu, 2023).

These studies resolve the cellular composition of the microenvironment and explain more, but their cohorts are small and they rarely put atlas features and routine clinical variables into one externally validated model.

## 3 Research gap

Taken together, the atlas studies are small and never place microenvironment features and clinical variables in the same model, while the imaging and clinical models are not externally validated; in PD-L1-low patients neither route shows stable discrimination. Whether a model that fuses single-cell immune features with routine clinical variables can hold up in an independent external cohort, and in the low-expression subgroup, therefore remains open.

## 4 Contributions

1. We build a response model that fuses single-cell immune features with 12 clinical variables, trained and validated in 1,248 patients, reaching an internal-validation AUC of 0.86 (Evidence: Fig. 2, Table 1).
2. The model keeps its discrimination in an independent external cohort of 312 patients, with an AUC of 0.83, 0.14 above the PD-L1 baseline (Evidence: Fig. 2).
3. In the PD-L1-low subgroup the model holds an AUC of 0.82 while the baseline falls to 0.58, showing that atlas features add information where PD-L1 fails (Evidence: Table 2, Section 3.2).
