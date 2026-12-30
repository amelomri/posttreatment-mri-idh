# Frozen records and their SHA-256

Every file in this folder, apart from this page, `REDACTIONS.md` and `SHA256SUMS.txt`, is either a
byte-identical copy of a record frozen or written during the study, or a copy in which patient identifiers
are replaced by codes. For a redacted copy, the table below gives the SHA-256 of the original file;
`REDACTIONS.md` gives the SHA-256 of both the original and the copy. Verify the files of this repository
from the repository root with:

```
shasum -a 256 -c protocol/SHA256SUMS.txt
```

The sub-folders repeat the folder names of the computer that ran the study (the frozen code refers to these
names). The file names keep the time stamps given when each file was frozen.

## Files in this folder

| File | What it is (paper wording) | SHA-256 of the original file | Copy |
|---|---|---|---|
| `protocol/paper2_ablation_bundle/inputs/AMENDMENT_ablation_frozen.md` | Post hoc architectural ablations: dated amendment | `d51f8557f7dc0af99f990e104df381cad069d662f04370129c465e7ed7ee11a0` | byte-identical |
| `protocol/paper2_ablation_bundle/inputs/SHA256SUMS_inputs` | SHA-256 of the input files of the post hoc ablations (file names only) | `12ea1e76a4490541d0d76b48fdfdf19ae9940c22b1c0b62c2ae50a8bb9511833` | byte-identical |
| `protocol/paper2_ablation_bundle/inputs/ablation_lock.json` | Post hoc architectural ablations: lock (amendment, code copy and inputs) | `000debd246c6e6cc6137bd90c666ea8d75dad84161dae69895a230e8167a6423` | byte-identical |
| `protocol/paper2_ablation_bundle/inputs/nnunet_sha256.txt` | SHA-256 of the nnU-Net segmentation weights (weights not included) | `c4707df294c0244c843102ccb2eba2d17f2f7a883a930a57d6c9a50f815920e5` | byte-identical |
| `protocol/paper2_amend_bundle/amend_lock.before_addendum_20261207_100616.json` | Amendment lock (before the evaluation addendum) | `47a7c8550e10f53dded5e721fd5718664865a6fce71fc9bea05a2d9d2a4c0c60` | byte-identical |
| `protocol/paper2_amend_bundle/inputs/PREREGISTRATION_amend_frozen.md` | Frozen protocol (with the amendment and its addendum) | `e500099436cb6f10445a6e08c2c884e01253f8a8c7b00faae86f748cf23882b6` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_amend_bundle/inputs/SHA256SUMS_inputs` | SHA-256 of the input files of the amendment (file names only) | `fcdaa5f6d233591b8bcceb635b1c14b76116d78806dc3494a7d5f38d25b50344` | byte-identical |
| `protocol/paper2_amend_bundle/inputs/amend_lock.json` | Evaluation addendum lock | `507f14b80bde9dae498fde6262daa290d9933d2545ecbac60aacc08d99cf5cba` | byte-identical |
| `protocol/paper2_amend_bundle/inputs/nnunet_sha256.txt` | SHA-256 of the nnU-Net segmentation weights (weights not included) | `c4707df294c0244c843102ccb2eba2d17f2f7a883a930a57d6c9a50f815920e5` | byte-identical |
| `protocol/paper2_amend_results/FINAL/final_thresholds_deterministic.json` | Frozen decision thresholds | `731286b410b9c688bcb18149a9d7bfc24c4ede429275442abed171fcba99133b` | byte-identical |
| `protocol/paper2_final_bundle/inputs/IMPLEMENTATION_ADDENDUM_NOTE_2026-12-11_UCSD_REORIENTATION.md` | Implementation note: lossless reorientation of the UCSD-PTGBM inputs | `14485331e7371eba46841cedf99bee478c75b7bbff1d69b387fd45bb3a170d22` | byte-identical |
| `protocol/paper2_final_bundle/inputs/IMPLEMENTATION_ADDENDUM_NOTE_2026-12-18_A0_REFERENCE.md` | Implementation note: reference file of the integrity check | `f62ab7eb3ddfd2cd6b49573c81dce6ee4ab7963bc1778b9bf40be9943f6bcb8a` | byte-identical |
| `protocol/paper2_final_bundle/inputs/IMPLEMENTATION_ADDENDUM_NOTE_2026-12-19_PHASE_B_RERUN.md` | Implementation note: rerun of the unblinded phase | `46c3179426dceb1d1c00cd58957b9c81c70a734a08cb6b891772865dadf75086` | byte-identical |
| `protocol/paper2_final_bundle/inputs/SHA256SUMS_inputs` | SHA-256 of the input files of the final evaluation (file names only) | `99e0b17ba64024ce995f2ca0b6955ce331b848251f79cfd62bbf67dbcd5cb783` | byte-identical |
| `protocol/paper2_final_bundle/inputs/final_lock.json` | Final evaluation lock | `941d36c32a4e0e1bfc7f19d703fcd66455e9c8ebd7f93a134c4363c3cac49e03` | byte-identical |
| `protocol/paper2_final_bundle/inputs/frozen_hashes.json` | Frozen SHA-256 values checked by the final evaluation | `d3ef67ebe186183d4d86b6d3a309acdbd6dd12c6b6dbbadab2a02541cfddd45b` | byte-identical |
| `protocol/paper2_final_bundle/inputs/gate0_versions.json` | Package versions of the radiomics environment, checked by the final evaluation | `347c0a72cf404cde9e6a8ab96c805b817c6bd19355433484dbc3609e02a6492f` | byte-identical |
| `protocol/paper2_final_bundle/inputs/models_final.json` | SHA-256 of the frozen final deep models (weights not included) | `6ec8793f26a7209ed3effd9482fd7085c4a3877877ef3802fd63d5c50695059a` | byte-identical |
| `protocol/paper2_final_bundle/inputs/nnunet_sha256.json` | SHA-256 of the nnU-Net segmentation weights (weights not included) | `6a6fcd884d084c0cebf7e5e9b8dfc3ba1a68ce382c4f7a0b8f99d77cc215d7ba` | byte-identical |
| `protocol/paper2_final_prelaunch/IMPLEMENTATION_ADDENDUM_2026-12-11.md` | Implementation addendum to the final evaluation | `6ab0d187152b20458a2cba276cd2694fe68bee54fa117e9e7550334bcf321926` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_2026-12-10.md` | Operational specifications of the final evaluation | `df2ac56edf7fdf13b1e55af40113bdef60adc288896faada4e967949b1c6c3ee` | byte-identical |
| `protocol/paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_SUPPLEMENT_2026-12-11.md` | Supplement to the operational specifications | `8c1887f1f123a69b2c974d0df34c23edc1d310043f5de8c6f2cfbce911dc8a23` | byte-identical |
| `protocol/paper2_final_prelaunch/code_freeze_20261211_1420/CODE_FREEZE.json` | Code freeze record of the evaluation code (code SHA-256 d301ce02...) | `6daf0a0ff7c66e92df7d49f86e4b941b746a112c49eb554033033aeee1f48b0c` | byte-identical |
| `protocol/paper2_final_prelaunch/code_freeze_20261211_1420/lambda_final.tar.gz` | Code archive of this evaluation code freeze (CODE_FREEZE.json in the same folder gives its code SHA-256) | `69d4c737b74e498d7950c30d9e44d8067a3462b743a0c5776ae98cc2ec2bd205` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_final_prelaunch/code_freeze_20261218_2207/CODE_FREEZE.json` | Code freeze record of the evaluation code (code SHA-256 0777a8da...) | `ccaf7cfb1607f3401870c9240663d67caf2a69d192e0f6866041041ee9ba2e9c` | byte-identical |
| `protocol/paper2_final_prelaunch/code_freeze_20261218_2207/lambda_final.tar.gz` | Code archive of this evaluation code freeze (CODE_FREEZE.json in the same folder gives its code SHA-256) | `5dcb0a942c59769bf8e652ef7c38427b4609eca7ea85280ab9045beb400908d9` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_final_prelaunch/code_freeze_20261219_0331/CODE_FREEZE.json` | Code freeze record of the evaluation code (code SHA-256 5af4cd83...) | `a66780a998b1b637b5e4d631465012fb8c04ebf3ae48f7892197a5574327947d` | byte-identical |
| `protocol/paper2_final_prelaunch/code_freeze_20261219_0331/lambda_final.tar.gz` | Code archive of this evaluation code freeze (CODE_FREEZE.json in the same folder gives its code SHA-256) | `1b445f3ea1a4b2f97e3140b6e74b635ead6692a57b18184f503dbb7798d87c17` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_final_prelaunch/final_lock_d66d4cd5_superseded_20261218.json` | Final evaluation lock, first version (superseded) | `d66d4cd53179f007b0daa635917de2f8630ea3da9b8bd4cfc4c3b651c28993d8` | byte-identical |
| `protocol/paper2_final_prelaunch/final_lock_ec53fc5f_superseded_20261219.json` | Final evaluation lock, second version (superseded) | `ec53fc5fcb261a71061657083849baab7b2d8ccf7cb9e268a225173106a202be` | byte-identical |
| `protocol/paper2_final_prelaunch/second_stage/frozen_20261210/SHA256SUMS` | SHA-256 of the frozen second-stage models (models not included) | `5a7ff086f9a8d68b2f5f0a08b96a997656b185347eb581b6a2123caa3ff3a5cb` | byte-identical |
| `protocol/paper2_final_results/L2/final_20261218_2210/shared/PHASE_A/SHA256SUMS` | Phase A outputs (checksum list) | `39f697fe57da61a0512129228e92e904172ce2e1713c2b59891ac801dbe62dc5` | byte-identical |
| `protocol/paper2_final_results/PHASE_B_RERUN_STARTED` | Unblinded-phase one-time rerun marker | `994402871c9e75a862e675afd17019de3cd1085f7a986fa0b3176a26388a10d4` | byte-identical |
| `protocol/paper2_final_results/PHASE_B_STARTED` | Unblinded-phase one-time start marker | `6b7344978567043bee7ad17a2418aab0841c3fa927edf9896d32920d3eea9129` | byte-identical |
| `protocol/paper2_final_results/post_hoc_treatment_strata_20261220/RULES.md` | Post hoc treatment strata: definitions recorded before any value was computed | `551751ef8f71092e891054c65433697ab4e567768c37c9d7a033e68db42236e7` | byte-identical |
| `protocol/paper2_final_results/post_hoc_treatment_strata_20261220/RULES.md.sha256` | SHA-256 record of the treatment-strata definitions | `63c24c2bca020496ab889d0210f2083f41f0238cb76d2bb6fed23ea7de137cdf` | byte-identical |
| `protocol/paper2_gate0_bundle/inputs/PREREGISTRATION.md` | Protocol text given to the radiomics feasibility analysis (lock context) | `c3981d04eb375806c4d1b0ada567accc5b2bfaec4edf0d396a976ea70736feb5` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_gate0_bundle/inputs/Paper2_study_protocol_v6.pdf` | Study protocol, version 6 (PDF) | `4646744f79939bf5e06767d40c725a15e67d2be8cd90e8cde037308210e1cc3e` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_gate0_lambda/gate0v6_20261129_1213/PREREG_FROZEN.md` | Freeze record of protocol version 6 | `df6a5a65ae1cc5feb317beceb0bc77a1d73aeeb4fac3efc01c70ae613a4ccb97` | byte-identical |
| `protocol/paper2_gate0_lambda/gate0v6_20261129_1213/gate0_lock.json` | Radiomics feasibility analysis lock | `d9eb6ed7e5ddd4f5add770a1c824007c55ebf1f40b5edc7af91d5c95db5be825` | byte-identical |
| `protocol/paper2_gate12_bundle/inputs/PREREGISTRATION_gate12_frozen.md` | Addendum on secondary comparisons and time-since-surgery strata | `cbe4217303439b41b1fd2c5ab3a0349f68d3e5ff23fdf90b6a257a59a14fff18` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_gate12_bundle/inputs/SHA256SUMS_inputs` | SHA-256 of the input files of the development stage (file names only) | `25817491ae5cc6d124f5d4f04e41dfe29e7202cd53d3d693d251150a237c5868` | byte-identical |
| `protocol/paper2_gate12_bundle/inputs/gate12_lock.json` | Lock of the development stage (interim futility and longitudinal-loss selection analyses) | `26a4dc721c647f87966c9ac2cc35c0e7c8d058bba32605bbc0ed6ef401cce6c6` | byte-identical |
| `protocol/paper2_gate12_bundle/inputs/nnunet_sha256.txt` | SHA-256 of the nnU-Net segmentation weights (weights not included) | `c4707df294c0244c843102ccb2eba2d17f2f7a883a930a57d6c9a50f815920e5` | byte-identical |
| `protocol/paper2_radiogenomics/lambda_ablation_20261228/kit/CODE_HASHES_ABLATION.txt` | Post hoc architectural ablations: code SHA-256 of the dated code copy | `ffdab14aa399a1206881fcf2c9ab9a6f46581dea5ea5d0d835a399188dd8b8eb` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/ADDENDUM_20261207_frozen_20261207_100616.md` | Evaluation addendum (text as frozen) | `53a1d9cf24242b904d4429d8b7fbed7f25c20947a7c9fdead2385ca9539db649` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/ADDENDUM_DRAFT_confirmed_20261207_100616.md` | Evaluation addendum: confirmed draft, from which the frozen text was made | `005dc7896673f97006d5031d675b2b1dd9104ad1ab299a19413eddcbf81692b7` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/ADDENDUM_FROZEN_20261207_100616.md` | Freeze record of the evaluation addendum (quality-control rule for failed automatic masks; second-stage models) | `0c983aedf1461f22f8541c932d0ca46289e24bf7678d87f5638122806a36a2e7` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/AMEND_FROZEN_20261204_093415.md` | Freeze record of the amendment on segmentation robustness | `5a70b8f16c60e98bc8252175bb234c4c1a2968920365abb1a1d920e73bd4f4fa` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/AMEND_FROZEN_20261204_225830.md` | Freeze record of the amendment on segmentation robustness, re-frozen after a launch fix (text, analyses and rules unchanged) | `c3b087398af7343ff3162126b9b741d3e223c417de3b897d2e269659d7d77da5` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/CODE_SHA_AFTER_FIX_20261130_0601.txt` | Code SHA-256 of the radiomics feasibility code after the verified-pairs fix | `faf0df2b00358f138c60aee077232c9207c797b80b1669262dab7d63c3851418` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/GATES12_FROZEN_20261130_090405.md` | Freeze record of the protocol with the decision rules of the interim futility and longitudinal-loss selection analyses | `e1ca12f453edd7f16de4698da22320ce7b6fb5af267e0aa63e59f452871bf4c6` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/GATES12_FROZEN_20261130_113202.md` | Freeze record of the same rules, re-frozen before the launch (amendment before the launch) | `9a6faaf35cc088a272ab9395dc219528ab6f4faddf4a84211de4303ad95457ac` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/GATES12_FROZEN_20261130_143637.md` | Freeze record of the same rules, re-frozen after a preprocessing fix (version used by the run) | `1fa8da51f9b8992d24fe15d0d23f2f47d02e5133418363179b58e6f79926c20e` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/GATES12_FROZEN_20261201_114013.md` | Freeze record of the addendum on secondary comparisons and time-since-surgery strata | `e6944127911ce41e89afa18d22423eac0d6162507081106a61ed0fb114dac24e` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_20261130_001154.md` | Protocol version 6 | `36564af18a61363fc95599f5bb098e91a80f0ec7b0089aef2d58c96a5902db5e` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_amend_20261204_093415.md` | Amendment on segmentation robustness | `a8a8249f63f09b436eeee7e94ca365366c37285218b77edfb29d5daae32b1db6` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_amend_20261204_225830.md` | Amendment on segmentation robustness, re-frozen after a launch fix | `46c80c3e424de096b620a8e5b98295d01b488fee7888e31d215b3ba5dee7b644` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261130_090405.md` | Protocol with the decision rules of the interim futility and longitudinal-loss selection analyses | `906dbc9fbc6fb74f2eee9e5d912b529ca70d7f25e67c33f24fd50878a7d9c574` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261130_113202.md` | Same rules, re-frozen before the launch | `49c0aa28ead8891bf5d6a7225b906b15b06155ee53bf74f30d5a78b2562df804` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261130_143637.md` | Same rules, re-frozen after a preprocessing fix (version used by the run) | `559c78bdcbef93f267325888c18f10a2ecbaafde3c5a058c3bd7aed02f2a3a5a` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_stage6_20261202_095431.md` | Final model specification, first freeze | `f17146e4f0ed497097ca1ee2ba6cda569129f96a626bae58e9f7622b7d4e1f4f` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_stage6_20261202_124541.md` | Final model specification, corrected (nested comparator) | `b7bc9727f5f852f5088ca22b6c36c24a1c4670bd5077993ea481434f9bc130e1` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_20261130_001154.txt` | Hash record of the protocol version 6 (radiomics feasibility analysis; names the split file) | `d6948b8cfdff231acfd3bac7d1d2bf2a5649d8eb44df2b1668a30fa8fa45e950` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_addendum_20261207_100616.txt` | Hash record of the evaluation addendum (quality-control rule for failed automatic masks; second-stage models) | `304d5aa8da0caa2b9e3d6d3142732ee461f748f5e5bd1ad36cfcc1e0ee24229c` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_amend_20261204_093415.txt` | Hash record of the amendment on segmentation robustness | `d7e136e0d9d872fd4c7597dddaca5d88fb4474c15db8577a93fe83457e355ec1` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_amend_20261204_225830.txt` | Hash record of the amendment on segmentation robustness, re-frozen after a launch fix (text, analyses and rules unchanged) | `c2f1b3b09fa611d5dac10f41cb1e8c53b81fe6ebced0c8999f9f3c4ef5a3c021` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_gates12_20261130_090405.txt` | Hash record of the protocol with the decision rules of the interim futility and longitudinal-loss selection analyses | `7b07b9f9169556f0128a81f61c99563382775913bb2de664382c660e789a937c` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_gates12_20261130_113202.txt` | Hash record of the same rules, re-frozen before the launch (amendment before the launch) | `f91541a40f6dd69105f9d328eaa7bcdefd5baa013146c6c7043edebe5c3686fb` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_gates12_20261130_143637.txt` | Hash record of the same rules, re-frozen after a preprocessing fix (version used by the run) | `631af47b18cd54ffa823ea24ed9fc7f4e4aaead6a0d0e66128cfe705a152263b` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_gates12_20261201_114013.txt` | Hash record of the addendum on secondary comparisons and time-since-surgery strata | `059343571b9a5a2f19d7113c0d3f270574ce810c37553bb382cf589c37298674` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_gates12_20261201_141118_helpers.txt` | Hash record of the helper-instance code of the development stage | `617a98e521be7d8b8030f445823a9e7b081e23b6c5d411c62cb0b04f63197680` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_stage6_20261202_095431.txt` | Hash record of the final model specification, first freeze | `f94eb52c7166e9c6dfcdf202e74fad48750ef27cb2e37cbdc135ce074f751891` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_stage6_20261202_124541.txt` | Hash record of the final model specification, corrected (nested comparator) | `5174fce46b007f54db6a08f293696d78574f299885ce4f3a95fee8fba190b0f8` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/SHA256_stage6_20261202_202229.txt` | Hash record of the final model specification, re-frozen after a launch fix (no rule changed) | `569ec56fc8f5a39e694240966cd397438774fa2a3292d8424a972863db5fa97d` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/STAGE6_FROZEN_20261202_095431.md` | Freeze record of the final model specification, first freeze | `023587b1224334effea47dac4173f16de041807034f172b3fe30a7c8e20892fb` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/STAGE6_FROZEN_20261202_124541.md` | Freeze record of the final model specification, corrected (nested comparator) | `ae3ce0e4dd85fcbcf5644aaedc352e0a2f4e85bffc5e736c9422a266c581cb28` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/STAGE6_FROZEN_20261202_202229.md` | Freeze record of the final model specification, re-frozen after a launch fix (no rule changed) | `24db021444adb5ec237f3e86e8a95f091df1e13200fd6e3bfd162b2a19a73621` | byte-identical |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate0_code_20261130_001154.tar.gz` | Code archive frozen with the protocol version 6 (radiomics feasibility analysis; names the split file) | `1536946762373170eed288e178816b1e4e820b9d637c07074c337ed3608abdf9` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261130_090405.tar.gz` | Code archive frozen with the protocol with the decision rules of the interim futility and longitudinal-loss selection analyses | `a5c545590b86e318d44cf428c7865100dd7b5b1c8d191aae76470f82c248a147` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261130_113202.tar.gz` | Code archive frozen with the same rules, re-frozen before the launch (amendment before the launch) | `86e2da69fb7d7c90672c75510f2dcfbb4c3f7f22e4ffc409a5393372b3535479` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261130_143637.tar.gz` | Code archive frozen with the same rules, re-frozen after a preprocessing fix (version used by the run) | `70a8a5d0d0388d2018ac4113cb8dbf3fc3e35d7ac8f8a24fb7d909d7c6eda165` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261201_114013.tar.gz` | Code archive frozen with the addendum on secondary comparisons and time-since-surgery strata | `38151e89da40a5742f6bea00adf3cb4c3565ea53baee1ff0651c6f61121d6e35` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261201_141118_helpers.tar.gz` | Code archive frozen with the helper-instance code of the development stage | `0f00b384356e9a8d697eaf2e1298a306d03d7c01b3f8c6a9ae951ea2c193166e` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/stage6_code_20261202_095431.tar.gz` | Code archive frozen with the final model specification, first freeze | `a984874bbcce51459e28847b843c461a8ed7ad688fb7bb24989d0e478b58efec` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/stage6_code_20261202_124541.tar.gz` | Code archive frozen with the final model specification, corrected (nested comparator) | `be4ff095b08b0ed6286e9e26c8a0dd1dbfb380f1f138d0faa1bc40d6c3a89fd5` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_radiogenomics/preregistration_frozen/stage6_code_20261202_202229.tar.gz` | Code archive frozen with the final model specification, re-frozen after a launch fix (no rule changed) | `5b0456a5b861a0628f3d308c488ba5aa8fa48de13d65f60ecd27ed0575094faf` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_stage6_bundle/inputs/PREREGISTRATION_stage6_frozen.md` | Final model specification, re-frozen after a launch fix | `9352a1df824ce3b25456e5225c89e41c32b94cdc2e162b02de22f0e4f2aecbc3` | redacted (`REDACTIONS.md`) |
| `protocol/paper2_stage6_bundle/inputs/SHA256SUMS_inputs` | SHA-256 of the input files of the final model specification (file names only) | `ae6c13a6ab2ade085391111c16e9c717ba0600870f64e9911a86156b8e5cfc1a` | byte-identical |
| `protocol/paper2_stage6_bundle/inputs/nnunet_sha256.txt` | SHA-256 of the nnU-Net segmentation weights (weights not included) | `c4707df294c0244c843102ccb2eba2d17f2f7a883a930a57d6c9a50f815920e5` | byte-identical |
| `protocol/paper2_stage6_bundle/inputs/stage6_lock.json` | Lock of the final model specification | `fd50f7f08aef64b1f4aeaf8b828b70c25c2dedda02d95cf5b15130c5546ca60c` | byte-identical |
| `protocol/paper2_stage6_results/FINAL/SHA256_final_models.txt` | SHA-256 of the final classical models (models not included) | `bf28e0c157972e9b8bf62e09a89082e03a46723ab55fa6e3a0ff952e46165183` | byte-identical |
| `protocol/paper2_stage6_results/FINAL/final_thresholds.json` | Decision thresholds of the final model specification (superseded by the frozen decision thresholds) | `c3b88f295f0b8ba5cb1eb8d1894e9720f847f1dc90e30cde0c74b545a4407152` | byte-identical |

## Code SHA-256

Each of these values is one SHA-256 over a set of code files. They can be recomputed only from the original
files: each set includes files that are here only as redacted copies (and, for the amendment, its lists of
examinations, which are not included).

| Code of the | Recorded in | Code SHA-256 |
|---|---|---|
| radiomics feasibility code and project code | `protocol/paper2_radiogenomics/preregistration_frozen/CODE_SHA_AFTER_FIX_20261130_0601.txt` | `984e3953fe413274905defd7ebce05863064844737892d8108a867927a7bfc36` |
| radiomics feasibility code, g0/ and configs/ only | `protocol/paper2_final_bundle/inputs/final_lock.json` | `e9582fffd902332195bb5a62a88cfc48488c1dd84e297e510b906cca636e28b7` |
| development stage | `protocol/paper2_gate12_bundle/inputs/gate12_lock.json` | `ba1b46fc13989a91fd6b5377dbec78040d57540315bcda04e3f9ea9324794757` |
| final model specification | `protocol/paper2_stage6_bundle/inputs/stage6_lock.json` | `11a4821c2b2c67e6dae3aefaae745ba3820985bafa8c57cd4068d92a7c320756` |
| segmentation-robustness amendment | `protocol/paper2_amend_bundle/inputs/amend_lock.json` | `085f284564f1cce6bd15612c85d42e488bd6d1cf3d53d8c1d398d07c14ae8488` |
| final evaluation | `protocol/paper2_final_bundle/inputs/final_lock.json` | `5af4cd830a0f19f9b8f1eaa4148b0897f927a2b71168584c737c5bd610259af8` |
| post hoc architectural ablations | `protocol/paper2_ablation_bundle/inputs/ablation_lock.json` | `aedd2d33404d45d6466bc82f13922e818dceb444c1d2490309008bd0984f6599` |

## Cited files in results/

Result tables cited by SHA-256 in the supplement; they are byte-identical copies in `results/`.

| File | SHA-256 |
|---|---|
| `results/paper2_final_results/post_hoc_treatment_strata_20261220/table.csv` | `1c1db923bef3fb1085394204fc33cbf76ee559ae0c4080bcbf1a0d89fa011ac2` |
| `results/paper2_final_results/FINAL_final_20261218_2210_rerun1/rq1.csv` | `fb36d58d416b940f5c40e122a1321700c7eebdb935d4aa8b1c111a323e92ea69` |
| `results/paper2_final_results/FINAL_final_20261218_2210_rerun1/primary.csv` | `fffc20c8f0154325b355b9fd58803935b11d915620be4d0f66743928e4a35e65` |

## Cited files not included

These files are cited by SHA-256 in the paper, its supplement or the records above, but are not included,
because they are the patient-level split or hold per-patient results. They are available from the
corresponding author on reasonable request, subject to the dataset usage agreements; their full SHA-256 is
given so that a copy can be verified.

| What it is (paper wording) | Why not included | SHA-256 |
|---|---|---|
| Split file | patient-level split | `70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2` |
| Final report | contains a per-patient table of predictions and labels | `2559acc2fdec1e8587b8430aa92202769444f851b0d39bd417fb8a33576e5d6d` |
| Held-out pre/post pairs (per patient) | per-patient results | `b835cb4dc192dd5e2d8c64eae124c2d6c2fe083f3df3d107c16d3d74f0841fec` |
| PDGM 1p/19q held-out probabilities (per patient) | per-patient predictions | `a90eddffaaa678abf74dd22e70db66d9573093b09c9130c9fea7f808f036d77e` |
| PDGM 1p/19q held-out probabilities, all models (per patient) | per-patient predictions | `a85f698fe918215047172fd39aca0eb902b7ddb19f3a182e9fbed05f2982a9cf` |
| Predictions under all conditions (per patient) | per-patient predictions | `d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e` |

## Other frozen records not included

| Original file | Why not included | SHA-256 |
|---|---|---|
| `paper2_radiogenomics/preregistration_frozen/ADDENDUM_DRAFT_confirmed_20261207_100616.pdf` | PDF print of the file of the same name ending in .md, included here as a redacted copy | `4fd6fb46de3204a8bf0ea6d8d0cccd8decf3a7c773fe8e55421a8e74117b320f` |
| `paper2_radiogenomics/preregistration_frozen/amend_code_20261204_093415.tar.gz` | code archive of the amendment; it contains lists of examinations | `97f4144b25ea4ec38ec790c73abb945e5881a52e2c5de7cd2a26f8f70d783ee4` |
| `paper2_radiogenomics/preregistration_frozen/amend_code_20261204_225830.tar.gz` | code archive of the amendment; it contains lists of examinations | `ca9200734d5716e26e929af13a1bcd41d8d8b4baecf1a5dbf7106c54747cbd4c` |
