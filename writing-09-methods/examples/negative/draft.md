# Methods (bad draft, kept as a negative example)

1. Preprocess every CT volume: resample to 1.0 x 1.0 x 1.5 mm, clip HU to [-1000, 400].
2. Crop 96 x 96 x 96 patches around nodule centroids.
3. Train nnUNet with AdamW, learning rate 0.0005, batch size 8, for 120 epochs.
4. Repeat training with 5 random seeds.
5. Evaluate with Dice and HD95.

The model reaches a Dice of 0.95 and clearly outperforms every published method. Runs were executed on 4 NVIDIA A100 GPUs.
