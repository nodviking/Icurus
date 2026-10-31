"""Train the Galaxy Zoo decision-tree head that ``model.zoobot.morphology`` needs.

No Zoobot 2.0 checkpoint with a vote-fraction head is published (only encoders), so this script fine-tunes
``FinetuneableZoobotTree`` on GZ DECaLS DR5 volunteer votes (DECaLS imaging = the Legacy Surveys family the
worker's cutouts come from), following zoobot's examples/finetuning/finetune_counts_full_tree.py.

Kaggle (T4, ~2-4 h for 50k galaxies, head_only then full):
    python train_zoobot_tree.py --root /kaggle/tmp/gz_decals_5 --max-galaxies 50000 --epochs 6 \
        --out /kaggle/working/models/zoobot_tree_dr5.ckpt
Then set ZOOBOT_TREE_CHECKPOINT=/kaggle/working/models/zoobot_tree_dr5.ckpt (or upload it to a private
Hugging Face repo and use hf:<repo>::<file>) and restart the Cosmos worker.

NOT RUN in the ICURUS build environment (no GPU, no access to the image archive): treat the first run on
Kaggle as the test, and check the printed validation numbers before relying on the head.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="download/cache directory for GZ DECaLS DR5 (~ tens of GB)")
    ap.add_argument("--encoder", default="hf_hub:mwalmsley/zoobot-encoder-convnext_nano")
    ap.add_argument("--max-galaxies", type=int, default=50000)
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--training-mode", default="full", choices=["full", "head_only"])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    from galaxy_datasets.pytorch.galaxy_datamodule import CatalogDataModule
    from galaxy_datasets.shared.gz_decals_5 import gz_decals_5
    from galaxy_datasets.transforms import default_view_config, get_galaxy_transform, minimal_view_config
    from sklearn.model_selection import train_test_split
    from zoobot.pytorch.training import finetune
    from zoobot.shared.schemas import decals_dr5_ortho_schema as schema

    train_val, _ = gz_decals_5(root=args.root, train=True, download=True)
    test, _ = gz_decals_5(root=args.root, train=False, download=True)
    train_val = train_val.sample(min(len(train_val), args.max_galaxies), random_state=0)
    test = test.sample(min(len(test), 2000), random_state=0)
    train, val = train_test_split(train_val, test_size=0.1, random_state=0)
    print(f"train {len(train)}  val {len(val)}  test {len(test)}  answers {len(schema.label_cols)}")

    dm = CatalogDataModule(label_cols=schema.label_cols, train_catalog=train, val_catalog=val, test_catalog=test,
                           batch_size=args.batch_size, num_workers=4,
                           train_transform=get_galaxy_transform(default_view_config()),
                           test_transform=get_galaxy_transform(minimal_view_config()))
    model = finetune.FinetuneableZoobotTree(name=args.encoder, schema=schema, training_mode=args.training_mode)
    save_dir = Path(args.out).parent / "zoobot_tree_run"
    trainer = finetune.get_trainer(save_dir=str(save_dir), logger=None, accelerator="auto", devices=1,
                                   max_epochs=args.epochs)
    trainer.fit(model, dm)
    best = trainer.checkpoint_callback.best_model_path
    shutil.copy(best, args.out)
    print("best checkpoint:", best, "->", args.out)

    # sanity check on held-out galaxies: expected vote fraction vs volunteer fraction, first question
    import torch

    from cosmos_worker.zoobot_adapter import vote_fractions

    tree = finetune.FinetuneableZoobotTree.load_from_checkpoint(args.out, map_location="cpu").eval()
    q = "smooth-or-featured-dr5"
    cols = [q + a for a in schema.question_answer_pairs[q]]
    errs = []
    dm.setup("test")
    with torch.no_grad():
        for i, batch in enumerate(dm.test_dataloader()):
            conc = tree(batch["image"]).numpy()
            votes = np.stack([batch[c].numpy() for c in cols], 1).astype(float)
            ok = votes.sum(1) > 0
            for c, v in zip(conc[ok], votes[ok]):
                pred = vote_fractions(c, schema)[q]["answers"]
                truth = v / v.sum()
                errs.append(abs(pred["featured-or-disk"] - truth[1]))
            if i >= 20:
                break
    print(f"held-out mean |error| of 'featured-or-disk' fraction: {np.mean(errs):.3f} over {len(errs)} galaxies")
    print(f"export ZOOBOT_TREE_CHECKPOINT={args.out}")


if __name__ == "__main__":
    main()
