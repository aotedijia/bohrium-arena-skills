## 1 研究背景

免疫检查点抑制剂改变了晚期肝细胞癌的一线治疗格局，但客观缓解率长期停留在 20%-30%，多数患者承受了治疗相关不良事件却未获益 [1]。

目前临床上最常用的响应标志物是 PD-L1 表达与肿瘤突变负荷，二者在不同队列中的判别能力并不稳定 [2,3]，在 PD-L1 低表达人群中尤其容易失效。

换言之，缺的不是更多候选标志物，而是一个能在低表达人群中仍保持判别能力、且可以外部验证的预测模型。

## 2 相关工作

### 2.1 基于影像与临床变量的模型

*比较维度：数据模态*

Wang 等以增强 CT 的影像组学特征预测响应，在 210 例单中心队列上取得 0.78 的 AUC，但未做外部验证 [4]。

Xu 等系统比较了 12 种机器学习模型，发现差异主要来自特征选择而非算法本身，但其数据不含免疫治疗人群 [5]。

这类模型易获取、可推广，但特征停留在表型层面，无法解释免疫微环境为何改变，跨中心迁移时判别能力下降明显。

### 2.2 基于单细胞与多组学的模型

*比较维度：数据模态*

Zhang 等用单细胞测序刻画了肝癌免疫微环境的细胞组成，识别出耗竭 CD8+ T 细胞等亚群，但停留在描述层面 [2]。

Li 等进一步把耗竭评分与响应关联起来，在两个公开队列中观察到显著相关，但未纳入临床变量，截断值在队列间也不一致 [3]。

Chen 等尝试多组学联合建模，AUC 相对单组学提升约 0.05，但样本量有限，也未单独评估 PD-L1 低表达亚组 [6]。

Liu 等系统梳理了 37 项研究，指出多数标志物缺乏独立外部验证，且研究间异质性使阈值难以统一 [1]。

这类工作能刻画免疫微环境的细胞组成，解释力强，但样本量普遍偏小，且很少把图谱特征与常规临床变量放在同一个模型里做外部验证。

## 3 研究空白

综上，现有工作的共同短板在于：图谱类研究样本量小、且未把微环境特征与临床变量放进同一模型，影像与临床模型又缺少外部验证，二者在 PD-L1 低表达人群中均未见稳定表现。因此，能否构建一个融合单细胞免疫图谱与常规临床变量、并在独立外部队列（尤其是低表达亚组）中验证的响应预测模型，仍是一个未解决的问题。

## 4 本文贡献

1. 构建了融合单细胞免疫图谱特征与 12 项临床变量的响应预测模型，在 1 248 例患者上训练与验证，内部验证 AUC 达 0.86（证据：图 2、表 1）。
2. 在 312 例独立外部验证队列中保持判别能力，AUC 为 0.83，较 PD-L1 基线提升 0.14（证据：图 2）。
3. 在 PD-L1 低表达亚组中，模型 AUC 仍为 0.82，而基线降至 0.58，说明图谱特征在低表达人群中补充了判别信息（证据：表 2、3.2 节）。

## 参考文献

[1] LIU F, XU J. External validation of immunotherapy biomarkers: a systematic review[J]. Journal of Immunotherapy, 2023, 46(5): 201-213. DOI: 10.1097/cji.0000000000000456.
[2] ZHANG W, CHEN Y. Single-cell atlas of the liver cancer immune microenvironment[J]. Hepatology, 2021, 74(3): 1201-1216. DOI: 10.1002/hep.31842.
[3] LI N, ZHOU M. T cell exhaustion predicts response to checkpoint blockade[J]. Cancer Cell, 2019, 36(2): 145-159. DOI: 10.1016/j.ccell.2019.06.004.
[4] WANG L, ZHAO H, SMITH JA. Radiomics predicts immunotherapy response in hepatocellular carcinoma[J]. Radiology, 2020, 297(1): 112-121. DOI: 10.1148/radiol.2020192841.
[5] XU H, MA L. Machine learning in liver cancer prognosis[J]. Briefings in Bioinformatics, 2018, 19(6): 1102-1114. DOI: 10.1093/bib/bby031.
[6] CHEN Y, PARK S. Multi-omics integration improves response prediction[J]. Nature Communications, 2022, 13: 4412. DOI: 10.1038/s41467-022-32154-9.
