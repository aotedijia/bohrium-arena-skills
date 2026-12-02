# Methods (draft)

1. Preprocess every CT volume: resample to 1.0 x 1.0 x 1.5 mm, clip HU to [-1000, 400], and normalise with the training-set mean and standard deviation.
2. Crop 96 x 96 x 96 patches around nodule centroids, keeping the foreground ratio above 0.3.
3. Train nnUNet with the AdamW optimiser, learning rate 0.001, batch size 8, for 120 epochs with a cosine schedule.
4. Repeat training with 5 random seeds and report the mean and standard deviation on the validation split.
5. Compare with a U-Net baseline under the same budget, then evaluate on the held-out test split with Dice and HD95.

The model reaches a Dice of 0.910 on the validation split and 0.902 on the test split. Runs were executed on 4 NVIDIA A100 GPUs.

Limitations: the cohort contains nodules larger than 3 mm only, so the pipeline does not apply when the target is smaller than the slice thickness.
