"""Amendment A: train the independent model with Paper 1's own launcher (brats_pipeline backend: same environment
variables, trainer nnUNetTrainer_BratsV1 = stage V1, SOTAHyperparams: 1,000 epochs, 250 iterations per epoch, batch 2,
nnUNetPlans 3d_fullres), only the dataset (905) and the fold ("all": every case trains, no validation split) differ.
  python train_all.py [--epochs N (rehearsal only)] [--device cuda|cpu] [--check]   (--check: build the trainer, no training)"""
import argparse
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=1000)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.epochs != 1000 and os.environ.get("G12_REHEARSAL") != "1":
        raise SystemExit("1,000 epochs are pre-registered")
    from brats_pipeline.config import DATASET_REGISTRY, SOTAHyperparams, TrainJob
    DATASET_REGISTRY["brats"]["nnunet_id"] = 905
    DATASET_REGISTRY["brats"]["folder"] = "Dataset905_IndepPost"
    job = TrainJob(dataset="brats", stage="V1", model="nnunet", epochs=a.epochs, fold="all", device=a.device,
                   hp=SOTAHyperparams())
    assert job.nnunet_trainer_name() == "nnUNetTrainer_BratsV1", job.nnunet_trainer_name()
    if a.check:                                  # rehearsal: build the trainer exactly as training would, then stop
        os.environ["BRATS_PIPELINE_EPOCHS"] = str(a.epochs)
        import torch
        from nnunetv2.run.run_training import get_trainer_from_args
        t = get_trainer_from_args("905", "3d_fullres", "all", job.nnunet_trainer_name(), "nnUNetPlans",
                                  device=torch.device(a.device))
        t.initialize()
        tr, val = t.do_split()
        print(dict(trainer=type(t).__name__, epochs=t.num_epochs, iterations=t.num_iterations_per_epoch,
                   batch=t.batch_size, n_train=len(tr), n_val=len(val), same_cases=sorted(tr) == sorted(val),
                   patch=list(t.configuration_manager.patch_size)), flush=True)
        return
    from brats_pipeline.backends.nnunet_backend import run_nnunet
    sys.exit(run_nnunet(job))


if __name__ == "__main__":
    main()
