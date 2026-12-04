## 1 Data and splits

Data come from LIDC-IDRI (version v2.1) split into train 70%, validation 15%, test 15%.

## 2 Method steps

1. Preprocess every CT volume: resample to 1.0 x 1.0 x 1.5 mm, clip HU to [-1000, 400], and normalise with the training-set mean and standard deviation.
2. Crop 96 x 96 x 96 patches around nodule centroids, keeping the foreground ratio above 0.3.
3. Train nnUNet with the AdamW optimiser, learning rate 0.001, batch size 8, for 120 epochs with a cosine schedule.
4. Repeat training with 5 random seeds and report the mean and standard deviation on the validation split.
5. Compare with a U-Net baseline under the same budget, then evaluate on the held-out test split with Dice and HD95.

## 3 Training and evaluation setup

Training uses optimizer AdamW, learning rate 0.001, batch size 8, epochs 120, weight decay 0.0001.

Random seed 42; 5 repeats; hardware NVIDIA A100 80GB x4; software python 3.10.13, torch 2.1.2+cu121, cuda 12.1, numpy 1.26.4.

## 4 Baselines

- Baseline U-Net: version 2015; same budget; metric dice

## 5 Reproducibility checklist

- Code version: 7f3c2a1
- Command: torchrun --nproc_per_node=4 train.py --config config.yaml
- Data access: LIDC-IDRI
- Key parameters: see the parameter table (27 rows)

## 6 Limitations

- Limitations: the cohort contains nodules larger than 3 mm only, so the pipeline does not apply when the target is smaller than the slice thickness.
