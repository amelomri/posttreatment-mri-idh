"""The job list of Phase A, identical on every instance (built from inputs_final only), and its dependencies.

  mask__<source>__<chunk>   A1 (GPU): nnU-Net masks. source M2_f<k> (eligible fold k), M1 (5-fold ensemble), indep
                            (independent model). Output masks/<scan>/{auto,indep}.nii.gz + info + QC.
  cond__<chunk>             CPU: mask conditions (g12.rq3masks.conditions) of each examination -> conds/<scan>/*.nii.gz
                            needs: every mask job
  infer__<variant>__f<k>_s<s>  A2 (GPU): rule-B inference of every condition by one fold model (npz built locally
                            on each instance from the condition masks, same code) ; needs: every cond job
  infer__multitask__f<k>_s<s>  A2: held-out UCSF-ALPTDG expert condition, visit 1 only (supplement 4)
  rad__<set>__<chunk>       A3 (CPU): Gate 0 features of every condition of a chunk of examinations, except the expert
                            condition of examinations with a LOCKED Gate 0 table (ALPTDG held-out); the PDGM pair
                            examinations have only their expert condition (LOCKED table): no job; needs: every cond
                            job (it reads the full condition list)
  gather                    main instance only: checksums, REPORT_PHASE_A.md; needs: every other job
"""
from .common import cfg
from .scans import final_scans

def _chunks(xs, n):
    return [xs[i:i + n] for i in range(0, len(xs), n)] if xs else []


def mask_plan(S=None):
    """{job id: (source, [scan ids])}"""
    S = final_scans(("alptdg_heldout", "ucsd")) if S is None else S
    C = cfg()["masks"]
    plan = {}
    el = S[S.eligible_source != ""]
    for src, g in sorted(el.groupby("eligible_source")):
        ids = sorted(g.scan_id)
        tag = "M1" if src == "M1" else f"M2_f{src.split(':')[1]}"
        n = C["m1_chunk"] if src == "M1" else 10 ** 6
        for i, ch in enumerate(_chunks(ids, n)):
            plan[f"mask__{tag}__{i}"] = (src, ch)
    for i, ch in enumerate(_chunks(sorted(S.scan_id), C["indep_chunk"])):
        plan[f"mask__indep__{i}"] = ("indep", ch)
    return plan


def cond_plan(S=None):
    S = final_scans() if S is None else S
    plan = {}
    for st, g in S.groupby("set"):
        for i, ch in enumerate(_chunks(sorted(g.scan_id), 50)):
            plan[f"cond__{st}__{i}"] = ch
    return plan


def model_jobs():
    out = [f"infer__{v}__f{k}_s{s}" for v in cfg()["variants"] for k in range(5) for s in range(3)]
    out += [f"infer__{cfg()['multitask']['variant']}__f{k}_s{s}" for k in range(5) for s in range(3)]
    return out


def all_jobs():
    """[(job id, kind, needs)] in claim order"""
    m, c = mask_plan(), cond_plan()
    J = [(j, "gpu", []) for j in m]
    J += [(j, "cpu", list(m)) for j in c]
    J += [(j, "gpu", list(c)) for j in model_jobs()]
    for j in rad_plan():                       # a3_radiomics reads all_conditions(): every cond job, as for inference
        J.append((j, "cpu", list(c)))
    J.append(("gather", "main", [j for j, _, _ in J]))
    return J


def rad_plan(S=None):
    """{job id: (set, [scan ids])}"""
    S = final_scans(("alptdg_heldout", "ucsd")) if S is None else S
    plan = {}
    for st, g in S.groupby("set"):
        for i, ch in enumerate(_chunks(sorted(g.scan_id), cfg()["radiomics"]["scans_per_job"])):
            plan[f"rad__{st}__{i}"] = (st, ch)
    return plan
