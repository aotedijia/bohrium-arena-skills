"""Training entry point (excerpt). Defaults are the values quoted in the methods section."""
import argparse
import os
import random

import numpy as np
import torch

SEED = 42
NUM_CLASSES = 2
PATCH_SIZE = 96


def get_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--lr", type=float, default=0.001)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--epochs", type=int, default=120)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", default="runs/lidc")
    return parser.parse_args()


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def main():
    args = get_args()
    set_seed(args.seed)
    print("training with lr=%s bs=%s epochs=%s" % (args.lr, args.batch_size, args.epochs))


if __name__ == "__main__":
    main()
